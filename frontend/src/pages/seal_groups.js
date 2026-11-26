import {request} from '../api.js';
import {el, display} from '../dom.js';
import {status, titleBlock, dataView} from '../widgets.js';

const title = '封签合组与同件判定';
const key = 'seal_groups';

function groupTable(overview) {
  const columns = [
    {name: 'group', label: '组号'},
    {name: 'version', label: '组版本'},
    {name: 'members', label: '组内封签（饰件）'},
    {name: 'shared_ticket', label: '共用现行票'},
  ];
  const rows = overview.groups.map(g => ({...g, members: g.members.join(' · ')}));
  return el('section', {class: 'ledger', 'aria-label': '封签组台账'},
    el('h2', {}, `封签组台账（结构代次 ${overview.epoch}）`),
    rows.length ? dataView(rows, columns, 'table')
      : status('暂无合组。先用下方相似度推荐确认疑似同件。'));
}

function differenceTable(overview) {
  const columns = [
    {name: 'code', label: '判异编号'},
    {name: 'left_piece', label: '封签 A'},
    {name: 'right_piece', label: '封签 B'},
  ];
  return el('section', {class: 'ledger', 'aria-label': '判异台账'},
    el('h2', {}, '已判不同件'),
    overview.differences.length ? dataView(overview.differences, columns, 'table')
      : status('暂无判异记录。'));
}

function suggestionTable(overview) {
  const columns = [
    {name: 'code', label: '建议号'},
    {name: 'piece', label: '封签'},
    {name: 'other_piece', label: '候选'},
    {name: 'score', label: '相似度'},
    {name: 'epoch', label: '生成时代次'},
    {name: 'state', label: '状态'},
  ];
  return el('section', {class: 'ledger', 'aria-label': '合组建议'},
    el('h2', {}, '合组建议（结构变化后旧建议自动失效）'),
    overview.suggestions.length ? dataView(overview.suggestions, columns, 'table')
      : status('暂无落账建议，可直接在推荐卡片上合组或判异。'));
}

function field(label, name, initial) {
  return el('label', {}, el('span', {}, label),
    el('input', {name, required: '', type: 'text', value: initial ?? ''}));
}

function recommendPanel(root, role, refresh) {
  const notice = status('');
  const resultBox = el('div', {class: 'records grid'});
  const form = el('form', {class: 'action'},
    el('h3', {}, '相似度推荐疑似同件'),
    el('p', {}, '按封袋描述、总重、贵重石数建模，排除同组与已判异封签。'),
    el('div', {class: 'fields'}, field('封签（饰件编号）', 'piece', 'JW-001')),
    el('button', {type: 'submit'}, '计算相似度'), notice);

  function actionButtons(card, epoch, left, right) {
    if (role !== 'reviewer') return el('p', {}, '仅复核员（班长）可合组或判异。');
    const codeBase = 'SG-' + new Date().getTime().toString(36).toUpperCase();
    const mergeBtn = el('button', {type: 'button'}, '确认合组');
    const diffBtn = el('button', {class: 'quiet', type: 'button'}, '判为不同件');
    mergeBtn.addEventListener('click', async () => {
      await act('/seal_groups/merge-groups', {
        code: codeBase + '-M', left_piece: left, right_piece: right, expected_epoch: epoch,
      }, mergeBtn);
    });
    diffBtn.addEventListener('click', async () => {
      await act('/seal_groups/mark-different', {
        code: codeBase + '-D', left_piece: left, right_piece: right, expected_epoch: epoch,
      }, diffBtn);
    });
    return el('div', {class: 'fields'}, mergeBtn, diffBtn);
  }

  async function act(path, payload, btn) {
    btn.disabled = true;
    notice.className = 'status';
    try {
      await request(path, payload);
      notice.textContent = '已落账，按新组重算推荐。';
      notice.classList.add('ok');
      await refresh();
      form.requestSubmit();
    } catch (error) {
      notice.textContent = error.message;
      notice.classList.add('error');
    } finally {
      btn.disabled = false;
    }
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    const piece = new FormData(form).get('piece');
    resultBox.replaceChildren();
    try {
      const data = await request('/seal_groups/recommend', {piece});
      if (!data.recommendations.length) {
        resultBox.replaceChildren(status('没有可推荐的疑似同件（其余封签或同组、或已判异）。'));
        return;
      }
      resultBox.replaceChildren(...data.recommendations.map(rec =>
        el('article', {class: 'record'},
          el('h3', {}, `${rec.other_piece}（封签 ${rec.other_seal}）`),
          el('dl', {},
            el('dt', {}, '相似度'), el('dd', {}, String(rec.score)),
            el('dt', {}, '依据'), el('dd', {}, rec.reasons.join('；')),
            el('dt', {}, '候选所在组'), el('dd', {}, display(rec.other_group))),
          actionButtons(rec, data.epoch, data.piece, rec.other_piece))));
    } catch (error) {
      resultBox.replaceChildren(status(error.message, 'error'));
    }
  });

  return el('section', {class: 'actions'}, form, el('section', {class: 'ledger'}, resultBox));
}

function manualPanel(role, refresh) {
  if (role !== 'reviewer') return null;
  const notice = status('');
  const form = el('form', {class: 'action'},
    el('h3', {}, '班长手动合组 / 判异（带代次复核）'),
    el('p', {}, '代次取自推荐结果或组台账；落账时若结构已变化会被退回，须按新组重算。'),
    el('div', {class: 'fields'},
      field('操作编号', 'code', 'GRP-'),
      field('封签 A', 'left_piece', 'JW-001'),
      field('封签 B', 'right_piece', 'JW-002'),
      field('结构代次 expected_epoch', 'expected_epoch', '0')),
    el('div', {class: 'fields'},
      el('button', {type: 'submit', name: 'op', value: 'merge'}, '确认合组'),
      el('button', {class: 'quiet', type: 'submit', name: 'op', value: 'diff'}, '判为不同件')),
    notice);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const fd = new FormData(form);
    const op = event.submitter?.value || 'merge';
    const payload = {
      code: fd.get('code'), left_piece: fd.get('left_piece'),
      right_piece: fd.get('right_piece'), expected_epoch: Number(fd.get('expected_epoch')),
    };
    try {
      await request(op === 'merge' ? '/seal_groups/merge-groups' : '/seal_groups/mark-different', payload);
      notice.className = 'status ok';
      notice.textContent = '已落账。';
      await refresh();
    } catch (error) {
      notice.className = 'status error';
      notice.textContent = error.message;
    }
  });
  return el('section', {class: 'actions'}, form);
}

export async function render(root, role) {
  const ledgers = el('div', {class: 'work stack'});
  const refresh = async () => {
    try {
      const overview = await request('/seal_groups');
      ledgers.replaceChildren(groupTable(overview), differenceTable(overview), suggestionTable(overview));
    } catch (error) {
      ledgers.replaceChildren(status(error.message, 'error'));
    }
  };
  root.replaceChildren(
    titleBlock('饰件签收', title,
      '换袋后用新封签再签收的同一饰件，按封袋描述、重量、石数推荐疑似同件；班长确认合组。同组共用一张现行票，见证仍认原封签。'),
    el('div', {class: 'work'},
      el('div', {}, ledgers),
      el('div', {class: 'actions'}, recommendPanel(root, role, refresh), manualPanel(role, refresh))));
  await refresh();
}

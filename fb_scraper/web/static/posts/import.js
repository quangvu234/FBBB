import { $, api, el, fmt, toast } from './shell.js';
import { day, guard } from './form-ui.js';
let refreshAll = () => {};
// ---------- Nhập dữ liệu ----------
export async function loadImports() {
  const data = await api('/api/analysis/imports');
  const body = $('imports-table').tBodies[0];
  body.replaceChildren(
    ...data.batches.map((b) => {
      const tr = el('tr');
      [day(b.imported_at, true), b.file_name, (b.file_format || '').toUpperCase()].forEach((v) =>
        tr.append(el('td', '', v)),
      );
      [
        b.total_rows,
        b.inserted,
        b.updated,
        b.duplicates,
        JSON.parse(b.errors || '[]').length,
      ].forEach((v) => tr.append(el('td', 'num', fmt(v))));
      return tr;
    }),
  );
  if (!data.batches.length) {
    const tr = el('tr');
    const td = el('td', 'empty', 'Chưa nhập dataset nào.');
    td.colSpan = 8;
    tr.append(td);
    body.append(tr);
  }
}
function showFile() {
  const file = $('import-form').file.files[0];
  $('file-name').textContent = file
    ? `${file.name} · ${(file.size / 1024 / 1024).toFixed(2)} MB`
    : 'Chọn tệp hoặc kéo thả vào đây';
}

export function initImports(onRefresh) {
  refreshAll = onRefresh;
  if (!$('import-form')) return;
  const zone = $('dropzone');
  const input = $('import-form').file;
  input.addEventListener('change', showFile);
  ['dragenter', 'dragover'].forEach((name) =>
    zone.addEventListener(name, () => zone.classList.add('drag')),
  );
  ['dragleave', 'drop'].forEach((name) =>
    zone.addEventListener(name, () => zone.classList.remove('drag')),
  );
  $('import-form')?.addEventListener(
    'submit',
    guard(async (event) => {
      event.preventDefault();
      const f = event.target;
      const file = f.file.files[0];
      if (!file) return;
      if (file.size > 20 * 1024 * 1024) throw new Error('Tệp lớn hơn 20 MB.');
      const buffer = new Uint8Array(await file.arrayBuffer());
      let binary = '';
      for (let i = 0; i < buffer.length; i += 0x8000)
        binary += String.fromCharCode(...buffer.subarray(i, i + 0x8000));
      const button = f.querySelector('button[type=submit]');
      button.disabled = true;
      try {
        const r = await api('/api/analysis/import', {
          file_name: file.name,
          data_base64: btoa(binary),
          dataset: f.dataset.value,
          format: f.format.value,
          table: f.table.value,
        });
        const box = $('import-result');
        box.hidden = false;
        box.replaceChildren(
          el('strong', '', `Dataset “${r.dataset}” (${r.format.toUpperCase()})`),
          el(
            'div',
            '',
            `${fmt(r.total_rows)} dòng · thêm ${fmt(r.inserted)} · cập nhật ${fmt(r.updated)}` +
              ` · trùng ${fmt(r.duplicates)} · lỗi ${fmt(r.errors.length)} · cảnh báo ${fmt(r.warnings.length)}`,
          ),
          el('div', '', 'Đã lưu dữ liệu. Mở Phân tích để phân tích các bài vừa nhập.'),
        );
        const issues = [
          ...r.errors.map((e) => `Dòng ${e.row}: ${e.error}`),
          ...r.warnings.map((e) => `Dòng ${e.row}: ${e.warning}`),
        ];
        if (issues.length) box.append(el('pre', '', issues.join('\n')));
        toast('Đã nhập dữ liệu.');
        f.reset();
        showFile();
        refreshAll();
      } finally {
        button.disabled = false;
      }
    }),
  );
}

'use strict';
// Find record boundaries in a worker. Never cut a quoted, multiline field in half.
function prepareCSV(text) {
  let start = 0,
    quoted = false,
    count = 0,
    header = '',
    dataStart = 0,
    chunkRows = 0;
  const chunks = [];
  const flush = (end) => {
    if (chunkRows) chunks.push(header + '\n' + text.slice(dataStart, end));
    dataStart = end;
    chunkRows = 0;
  };
  for (let i = 0; i <= text.length; i++) {
    const c = text[i];
    if (c === '"') {
      if (quoted && text[i + 1] === '"') i++;
      else quoted = !quoted;
    } else if (!quoted && (c === '\n' || c === '\r' || i === text.length)) {
      const bare = text.slice(start, i).trim();
      if (c === '\r' && text[i + 1] === '\n') i++;
      if (bare) {
        if (!header) {
          header = bare;
          dataStart = i + 1;
        } else {
          count++;
          chunkRows++;
          if (chunkRows >= 24000 || i - dataStart > 5_000_000) flush(i + 1);
        }
      }
      start = i + 1;
    }
  }
  if (quoted) throw Error('Unclosed CSV quote.');
  if (!count) throw Error('Include column headers and at least one reading.');
  flush(text.length);
  const names = [];
  let cell = '';
  for (let i = 0; i <= header.length; i++) {
    const c = header[i];
    if (c === '"') {
      if (quoted && header[i + 1] === '"') {
        cell += '"';
        i++;
      } else quoted = !quoted;
    } else if (!quoted && (c === ',' || i === header.length)) {
      names.push(cell.trim());
      cell = '';
    } else cell += c;
  }
  if (new Set(names).size !== names.length) throw Error('Duplicate header name.');
  return { headers: names, chunks, count };
}
onmessage = async ({ data }) => {
  try {
    const text =
      typeof data === 'string'
        ? data
        : new TextDecoder('utf-8', { fatal: true }).decode(await data.arrayBuffer());
    postMessage(prepareCSV(text.replace(/^\uFEFF/, '')));
  } catch (e) {
    postMessage({ error: e instanceof TypeError ? 'Use a UTF-8 CSV file.' : e.message });
  }
};

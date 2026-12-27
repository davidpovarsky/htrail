"use strict";
/* One QR size only: version 5, correction M, up to 84 bytes. Enough for https://DOMAIN/join#CODE. */
function qrModules(text) {
  const bytes = new TextEncoder().encode(text), size = 37, blocks = 2, data = 43, check = 24;
  if (bytes.length > 84) throw new RangeError("too long for this QR size");
  const bits = [];
  const put = (value, count) => { while (count--) bits.push(value >> count & 1); };
  put(4, 4); put(bytes.length, 8); bytes.forEach(b => put(b, 8)); put(0, 4);
  while (bits.length % 8) bits.push(0);
  const words = [];
  for (let i = 0; i < bits.length; i += 8) words.push(parseInt(bits.slice(i, i + 8).join(""), 2));
  for (let pad = 0xEC; words.length < blocks * data; pad ^= 0xEC ^ 0x11) words.push(pad);

  const times = (a, b) => { let r = 0; for (; b; b >>= 1) { if (b & 1) r ^= a; a = a << 1 ^ (a & 128 ? 0x11D : 0); } return r; };
  let divisor = [1];
  for (let i = 0, root = 1; i < check; i++, root = times(root, 2)) {
    const next = [...divisor, 0];
    divisor.forEach((c, j) => next[j + 1] ^= times(c, root));
    divisor = next;
  }
  const parts = Array.from({length: blocks}, (_, n) => {
    const own = words.slice(n * data, (n + 1) * data), rest = [...own, ...Array(check).fill(0)];
    for (let i = 0; i < data; i++) { const lead = rest[i]; divisor.forEach((c, j) => rest[i + j] ^= times(c, lead)); }
    return [...own, ...rest.slice(data)];
  });
  /* The two blocks take turns, first their data and then their correction. */
  const stream = parts[0].flatMap((_, i) => parts.map(part => part[i]));

  const grid = Array.from({length: size}, () => Array(size).fill(null));
  const square = (x, y, half, dark) => {
    for (let dy = -half; dy <= half; dy++) for (let dx = -half; dx <= half; dx++)
      if (grid[y + dy]?.[x + dx] !== undefined) grid[y + dy][x + dx] = dark(Math.max(Math.abs(dx), Math.abs(dy)));
  };
  for (const [x, y] of [[3, 3], [size - 4, 3], [3, size - 4]]) square(x, y, 4, d => d !== 2 && d !== 4);
  square(30, 30, 2, d => d !== 1);
  for (let i = 8; i < size - 8; i++) grid[6][i] = grid[i][6] = i % 2 === 0;
  /* Correction M with mask 0, protected as the standard asks. */
  const format = 0b101010000010010;
  for (let i = 0; i < 15; i++) {
    const on = !!(format >> i & 1);
    if (i < 6) grid[i][8] = on; else if (i < 8) grid[i + 1][8] = on; else if (i === 8) grid[8][7] = on; else grid[8][14 - i] = on;
    if (i < 8) grid[8][size - 1 - i] = on; else grid[size - 15 + i][8] = on;
  }
  grid[size - 8][8] = true;

  let bit = 0;
  for (let right = size - 1; right > 0; right -= 2) {
    if (right === 6) right = 5;
    const up = (right + 1 & 2) === 0;
    for (let step = 0; step < size; step++) for (const x of [right, right - 1]) {
      const y = up ? size - 1 - step : step;
      if (grid[y][x] !== null) continue;
      grid[y][x] = !!((stream[bit >> 3] ?? 0) >> 7 - (bit & 7) & 1) !== ((x + y) % 2 === 0);
      bit++;
    }
  }
  return grid;
}

function qrImage(text, label) {
  const grid = qrModules(text), ns = "http://www.w3.org/2000/svg", quiet = 4, side = grid.length + 2 * quiet;
  const svg = document.createElementNS(ns, "svg"), path = document.createElementNS(ns, "path");
  svg.setAttribute("viewBox", `0 0 ${side} ${side}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", label);
  svg.setAttribute("shape-rendering", "crispEdges");
  path.setAttribute("fill", "#000");
  path.setAttribute("d", grid.flatMap((row, y) => row.map((on, x) => on ? `M${x + quiet} ${y + quiet}h1v1h-1z` : "")).join(""));
  svg.append(path);
  return svg;
}
if (typeof module !== "undefined") module.exports = {qrModules};

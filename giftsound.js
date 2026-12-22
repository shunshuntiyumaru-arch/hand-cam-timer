/* ギフトの音：選んだ動画・音源から音だけを取り出し、モノラル24kHzの小さな WAV にする（4秒を超えるものは約1/4に圧縮する。配信画面と管理サイトの両方が、ファイルを選んだときだけ読み込む）。
   切り詰めも無音の除去もせず、そのまま全部使う。終わりのフェードアウトは鳴らすときにかける（index.html の gsndPlay）。
   MAX_SEC より長いファイルだけは、そこで切る。Firestore のルールの上限が 200KB（WAV で約4秒）なので、WAV_SEC を超える音は圧縮する（10秒で約120KB） */
export const MAX_SEC = 10;
const WAV_SEC = 4;
const RATE = 24000;
const offline = n => new (window.OfflineAudioContext || window.webkitOfflineAudioContext)(1, n, RATE);

export async function make(file) {
  const src = await decode(await file.arrayBuffer());
  const cut = src.duration > MAX_SEC + .05, n = Math.max(1, Math.ceil(Math.min(MAX_SEC, src.duration) * RATE)), oc = offline(n);
  const node = oc.createBufferSource(); node.buffer = src; node.connect(oc.destination); node.start(0);
  const x = (await oc.startRendering()).getChannelData(0);
  let peak = 0; for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(x[i]));
  if (peak < .003) throw new Error('silent');
  return { wav: (n > WAV_SEC * RATE ? pack : wav)(x, Math.min(8, .9 / peak)), cut };   // 小さすぎる・大きすぎる音は、大きさをそろえる
}
/* 圧縮（IMA ADPCM と同じ計算。1つの音の点を4ビットで表す）。ブラウザが読める保証がない形なので、戻すのもここでする。形：'HGA1'・点の数・4ビットずつの並び */
const STEP = [7];
for (const t of '8 9 10 11 12 13 14 16 17 19 21 23 25 28 31 34 37 41 45 50 55 60 66 73 80 88 97 107 118 130 143 157 173 190 209 230 253 279 307 337 371 408 449 494 544 598 658 724 796 876 963 1060 1166 1282 1411 1552 1707 1878 2066 2272 2499 2749 3024 3327 3660 4026 4428 4871 5358 5894 6484 7132 7845 8630 9493 10442 11487 12635 13899 15289 16818 18500 20350 22385 24623 27086 29794 32767'.split(' ')) STEP.push(+t);
const MOVE = [-1, -1, -1, -1, 2, 4, 6, 8];
function next(s, c) {                                  // 4ビットの値 c で、いまの音の高さ（s.p）と刻み（s.i）を進める
  const st = STEP[s.i]; let d = st >> 3;
  if (c & 4) d += st; if (c & 2) d += st >> 1; if (c & 1) d += st >> 2;
  s.p = Math.max(-32768, Math.min(32767, s.p + (c & 8 ? -d : d))); s.i = Math.max(0, Math.min(88, s.i + MOVE[c & 7]));
  return s.p;
}
function pack(x, k) {
  const n = x.length, u8 = new Uint8Array(8 + Math.ceil(n / 2)), s = { p: 0, i: 0 };
  [...'HGA1'].forEach((c, i) => { u8[i] = c.charCodeAt(0); }); new DataView(u8.buffer).setUint32(4, n, true);
  for (let j = 0; j < n; j++) {
    let d = Math.round(Math.max(-1, Math.min(1, x[j] * k)) * 32767) - s.p, c = 0, st = STEP[s.i];
    if (d < 0) { c = 8; d = -d; }
    if (d >= st) { c |= 4; d -= st; } st >>= 1; if (d >= st) { c |= 2; d -= st; } st >>= 1; if (d >= st) c |= 1;
    next(s, c); u8[8 + (j >> 1)] |= j & 1 ? c << 4 : c;
  }
  return u8.buffer;
}
export function unpack(ab) {                           // 圧縮した音を、鳴らせる形（AudioBuffer）に戻す
  const u8 = new Uint8Array(ab), n = Math.min(new DataView(ab).getUint32(4, true), (u8.length - 8) * 2, MAX_SEC * RATE), s = { p: 0, i: 0 };
  const b = offline(1).createBuffer(1, Math.max(1, n), RATE), x = b.getChannelData(0);
  for (let j = 0; j < n; j++) x[j] = next(s, j & 1 ? u8[8 + (j >> 1)] >> 4 : u8[8 + (j >> 1)] & 15) / 32768;
  return b;
}
/* ブラウザにそのまま読ませる。動画の形を読めないブラウザのために、だめなら mp4 / mov から音の部分（AAC）だけを抜き出して読ませる */
async function decode(ab) {
  try { return await offline(1).decodeAudioData(ab.slice(0)); }
  catch (e) { const aac = mp4Audio(new Uint8Array(ab)); if (!aac) throw e; return await offline(1).decodeAudioData(aac); }
}
function wav(x, k) {
  const n = x.length, v = new DataView(new ArrayBuffer(44 + n * 2)), str = (o, t) => [...t].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); str(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, RATE, true); v.setUint32(28, RATE * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data'); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, x[i] * k)) * 32767), true);
  return v.buffer;
}

/* ---------- mp4 / mov から AAC の音を抜き出し、ADTS（.aac と同じ形）にする ---------- */
function mp4Audio(u8) {
  const v = new DataView(u8.buffer), u32 = o => v.getUint32(o), tag = o => String.fromCharCode(u8[o], u8[o + 1], u8[o + 2], u8[o + 3]);
  const kids = (a, b) => {                              // a〜b に並んだ箱 {t: 種類, a: 中身の始まり, b: 終わり}
    const out = [];
    while (a + 8 <= b) {
      let n = u32(a), h = 8;
      if (n === 1) { n = u32(a + 8) * 2 ** 32 + u32(a + 12); h = 16; } else if (n === 0) n = b - a;
      if (n < h || a + n > b) break;
      out.push({ t: tag(a + 4), a: a + h, b: a + n }); a += n;
    }
    return out;
  };
  const get = (x, ...path) => path.reduce((c, t) => c && kids(c.a, c.b).find(k => k.t === t), x);
  if (u8.length < 16 || !['ftyp', 'moov', 'mdat', 'wide', 'free'].includes(tag(4))) return null;
  const moov = kids(0, u8.length).find(k => k.t === 'moov'); if (!moov) return null;
  let any = false;
  for (const trak of kids(moov.a, moov.b).filter(k => k.t === 'trak')) {
    const hdlr = get(trak, 'mdia', 'hdlr'), stbl = get(trak, 'mdia', 'minf', 'stbl');
    if (!hdlr || !stbl || tag(hdlr.a + 8) !== 'soun') continue;
    any = true;
    const box = t => get(stbl, t), stsd = box('stsd'), stsz = box('stsz'), stsc = box('stsc'), stco = box('stco'), co64 = box('co64');
    if (!stsd || !stsz || !stsc || !(stco || co64) || tag(stsd.a + 12) !== 'mp4a') continue;
    const cfg = aacConfig(u8, stsd); if (!cfg) continue;
    const count = u32(stsz.a + 8), same = u32(stsz.a + 4), size = i => same || u32(stsz.a + 12 + i * 4);
    const co = stco || co64, chunks = u32(co.a + 4), at = i => stco ? u32(co.a + 8 + i * 4) : u32(co.a + 8 + i * 8) * 2 ** 32 + u32(co.a + 12 + i * 8);
    const runs = u32(stsc.a + 4), run = i => ({ first: u32(stsc.a + 8 + i * 12), per: u32(stsc.a + 12 + i * 12) });
    let total = 0; for (let i = 0; i < count; i++) total += size(i) + 7;
    const out = new Uint8Array(total); let o = 0, s = 0;
    for (let c = 0, r = 0; c < chunks && s < count; c++) {
      while (r + 1 < runs && run(r + 1).first <= c + 1) r++;
      let p = at(c);
      for (let k = run(r).per; k > 0 && s < count; k--, s++) {
        const n = size(s), len = n + 7; if (p + n > u8.length) return null;
        out.set([0xff, 0xf1, (cfg.aot - 1) << 6 | cfg.freq << 2 | cfg.ch >> 2, (cfg.ch & 3) << 6 | len >> 11, len >> 3 & 255, (len & 7) << 5 | 31, 0xfc], o);
        out.set(u8.subarray(p, p + n), o + 7); o += len; p += n;
      }
    }
    if (o) return out.slice(0, o).buffer;
  }
  if (!any) throw new Error('silent');                 // 音のない動画
  return null;
}
function aacConfig(u8, stsd) {                          // esds の中の AudioSpecificConfig（mov では wave の中に入っているので、名前で探す）
  for (let i = stsd.a; i + 12 < stsd.b; i++) {
    if (u8[i] !== 0x65 || u8[i + 1] !== 0x73 || u8[i + 2] !== 0x64 || u8[i + 3] !== 0x73) continue;
    let p = i + 8;
    const open = t => { if (u8[p++] !== t) return false; while (u8[p++] & 0x80); return true; };
    if (!open(3)) return null; p += 3;
    if (!open(4)) return null; p += 13;
    if (!open(5)) return null;
    let pos = p * 8; const bits = n => { let x = 0; while (n--) { x = x << 1 | u8[pos >> 3] >> (7 - (pos & 7)) & 1; pos++; } return x; };
    let aot = bits(5); const freq = bits(4), ch = freq === 15 ? 0 : bits(4);
    if (aot === 5 || aot === 29) { if (bits(4) === 15) return null; aot = bits(5); }   // HE-AAC：もとの AAC として読ませる
    return freq < 13 && ch >= 1 && ch <= 7 && aot >= 1 && aot <= 4 ? { aot, freq, ch } : null;
  }
  return null;
}

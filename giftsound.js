/* ギフトの音：選んだ動画・音源から音だけを取り出し、モノラル24kHzの小さな WAV にする（配信画面と管理サイトの両方が、ファイルを選んだときだけ読み込む）。
   切り詰めも無音の除去もせず、そのまま全部使う。終わりのフェードアウトは鳴らすときにかける（index.html の gsndPlay）。
   長すぎるファイルだけは MAX_SEC で切る（Firestore のルールの上限が 200KB＝約4秒のため） */
export const MAX_SEC = 4;
const RATE = 24000;
const offline = n => new (window.OfflineAudioContext || window.webkitOfflineAudioContext)(1, n, RATE);

export async function make(file) {
  const src = await decode(await file.arrayBuffer());
  const cut = src.duration > MAX_SEC + .05, n = Math.max(1, Math.ceil(Math.min(MAX_SEC, src.duration) * RATE)), oc = offline(n);
  const node = oc.createBufferSource(); node.buffer = src; node.connect(oc.destination); node.start(0);
  const x = (await oc.startRendering()).getChannelData(0);
  let peak = 0; for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(x[i]));
  if (peak < .003) throw new Error('silent');
  return { wav: wav(x, Math.min(8, .9 / peak)), cut };   // 小さすぎる・大きすぎる音は、大きさをそろえる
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

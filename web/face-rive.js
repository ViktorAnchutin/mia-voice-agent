// Experimental Rive face for Mia ("Rive (beta)" in the face picker). Same API as face3d.js.
//
// web/mia.riv is a rigged 2D vector character with one state machine, "Mia", whose number
// inputs this file sets every frame (contract: web/rive-authoring-spec.md):
//   visemeA/I/U/E/O  mouth shapes, 0..100       visemePP / visemeFF  pressed lips / teeth on lip
//   smile, browSoft  0..100                     browRaise    -100 (frown) .. 100 (raised)
//   gazeX, gazeY     -100..100                  headYaw / headPitch / headRoll  -100..100
//   blink            eyelids, 0..100
//   gesture          0 rest, 1 wave, 2 explain, 3 open hands, 4 hand on heart, 5 count on fingers,
//                    6 hands to self, 7 palms together, 8 shrug, 9 hand flick, 10 explain (other
//                    hand), 11 listening pose
// Any .riv that follows that contract can replace mia.riv with no change here; inputs a file
// does not have are simply skipped.
//
// The behaviour (what the numbers should be) is the same as the 3D face's: words become
// visemes and play only while her audio is sounding, with blinks, gaze, brows, smiles, head
// motion and a manner per state (idle / listening / thinking / speaking). The lip-sync and
// state logic is taken from face3d.js; only the output stage differs.

const RIVE_VERSION = '2.55.1'; // @rive-app/canvas, pinned
const RIVE_JS = `https://cdn.jsdelivr.net/npm/@rive-app/canvas@${RIVE_VERSION}/rive.js`;
const RIVE_WASM = `https://cdn.jsdelivr.net/npm/@rive-app/canvas@${RIVE_VERSION}/rive.wasm`;
const RIV_URL = new URL('./mia.riv', import.meta.url).href;
const STATE_MACHINE = 'Mia';
export const MODEL_CREDIT = 'Vector character (beta): our own Mia artwork · <a href="https://rive.app" target="_blank" rel="noopener">Rive</a> runtime';

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const smooth = (a, b, v) => { const x = clamp((v - a) / (b - a)); return x * x * (3 - 2 * x); };
const rand = (a, b) => a + Math.random() * (b - a);
const ease = (dt, rate) => 1 - Math.exp(-dt * rate);
// slow organic wobble in -1..1 (a few sines that never line up)
const drift = (t, seed) => (Math.sin(t * 0.61 + seed) + Math.sin(t * 1.13 + seed * 2.3) * 0.6 + Math.sin(t * 0.27 + seed * 4.1) * 0.9) / 2.5;

// ---------------------------------------------------------------------------
// Words -> visemes. A small English letter-to-sound rule set; good enough to put
// closed lips on p/b/m, teeth on f/v/s, rounded lips on oo/w/sh and open jaws on
// the right vowels. Each viseme is a mix of the model's five mouth shapes.
// ---------------------------------------------------------------------------
const SHAPES = {
  PP: { P: 1 }, FF: { F: 1, I: 0.06 }, TH: { A: 0.14, I: 0.18 }, DD: { I: 0.24, A: 0.1 }, kk: { A: 0.24, E: 0.1 },
  CH: { U: 0.5, I: 0.1 }, SS: { I: 0.34, E: 0.1 }, nn: { I: 0.18, A: 0.08 }, RR: { U: 0.34, O: 0.14 }, W: { U: 0.7 }, Y: { I: 0.4 },
  aa: { A: 0.8 }, E: { E: 0.66, A: 0.1 }, I: { I: 0.72, E: 0.06 }, O: { O: 0.8 }, U: { U: 0.82 },
};
const VOWELS = new Set(['aa', 'E', 'I', 'O', 'U']);
const COMMON = {
  the: 'TH aa', a: 'aa', i: 'aa I', im: 'aa I PP', ill: 'aa I nn', ive: 'aa I FF', id: 'aa I DD', you: 'Y U', your: 'Y O RR', youre: 'Y O RR',
  to: 'DD U', do: 'DD U', too: 'DD U', two: 'DD U', who: 'U', of: 'aa FF', are: 'aa RR', was: 'W aa SS', were: 'W RR', what: 'W aa DD',
  one: 'W aa nn', once: 'W aa nn SS', they: 'TH E I', there: 'TH E RR', their: 'TH E RR', where: 'W E RR', here: 'I RR', have: 'aa FF',
  love: 'nn aa FF', lovely: 'nn aa FF nn I', some: 'SS aa PP', come: 'kk aa PP', done: 'DD aa nn', people: 'PP I PP nn', would: 'W U DD',
  could: 'kk U DD', should: 'CH U DD', know: 'nn O', ok: 'O kk E I', okay: 'O kk E I', mia: 'PP I aa', hi: 'aa I', hey: 'E I', me: 'PP I',
  we: 'W I', he: 'I', she: 'CH I', be: 'PP I', so: 'SS O', no: 'nn O', go: 'kk O', oh: 'O', really: 'RR I nn I', great: 'kk RR E I DD',
  does: 'DD aa SS', said: 'SS E DD', says: 'SS E SS', want: 'W aa nn DD', dont: 'DD O nn DD', wont: 'W O nn DD', friend: 'FF RR E nn DD',
  friends: 'FF RR E nn SS', any: 'E nn I', many: 'PP E nn I', been: 'PP I nn', because: 'PP I kk aa SS', give: 'kk I FF', live: 'nn I FF',
  sure: 'CH U RR', year: 'Y I RR', busy: 'PP I SS I', idea: 'aa I DD I aa', into: 'I nn DD U', our: 'aa U RR', hello: 'E nn O',
  yeah: 'Y E aa', maybe: 'PP E I PP I', favorite: 'FF E I FF RR I DD', something: 'SS aa PP TH I nn', someone: 'SS aa PP W aa nn', every: 'E FF RR I',
  everyone: 'E FF RR I W aa nn', movie: 'PP U FF I', movies: 'PP U FF I SS', music: 'PP Y U SS I kk', laugh: 'nn aa FF', tell: 'DD E nn',
  little: 'nn I DD nn', person: 'PP RR SS nn', weekend: 'W I kk E nn DD', together: 'DD U kk E TH RR', about: 'aa PP aa U DD', haha: 'aa aa', hmm: 'PP', mhm: 'PP PP', other: 'aa TH RR', another: 'aa nn aa TH RR', beautiful: 'PP Y U DD I FF nn',
};
const NUMBERS = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'];
// [pattern at the current position, visemes, only at word start?]
const RULES = [
  [/^kn/, 'nn', true], [/^wr/, 'RR', true], [/^(tion|sion|cian)/, 'CH nn'], [/^ture/, 'CH RR'], [/^ough/, 'O'], [/^augh/, 'aa FF'],
  [/^eigh/, 'E I'], [/^igh/, 'aa I'], [/^(tch|dge)/, 'CH'], [/^sch/, 'SS kk'], [/^qu/, 'kk W'], [/^(ch|sh|zh)/, 'CH'], [/^th/, 'TH'],
  [/^ph/, 'FF'], [/^wh/, 'W'], [/^ck/, 'kk'], [/^ng/, 'nn'], [/^gh/, ''],
  [/^(oo|ue|ew|eu|ui)/, 'U'], [/^(ee|ea|ie)/, 'I'], [/^ow$/, 'O'], [/^(ou|ow)/, 'aa U'], [/^(ai|ay|ei|ey)/, 'E I'], [/^oa/, 'O'],
  [/^(au|aw)/, 'O'], [/^(oi|oy)/, 'O I'], [/^(er|ir|ur)(?![aeiou])/, 'RR'], [/^ar(?![aeiou])/, 'aa RR'], [/^or(?![aeiou])/, 'O RR'],
  // "magic e": make, like, home, use, these
  [/^a(?=[^aeiouwyx]e(s|d|ly|ment)?$)/, 'E I'], [/^i(?=[^aeiouwyx]e(s|d|ly)?$)/, 'aa I'], [/^o(?=[^aeiouwyx]e(s|d|ly)?$)/, 'O'],
  [/^u(?=[^aeiouwyx]e(s|d|ly)?$)/, 'U'], [/^e(?=[^aeiouwyx]e(s|d)?$)/, 'I'],
  [/^a/, 'aa'], [/^e/, 'E'], [/^i/, 'I'], [/^o/, 'O'], [/^u/, 'aa'],
  [/^[pbm]+/, 'PP'], [/^[fv]+/, 'FF'], [/^[td]+/, 'DD'], [/^[nl]+/, 'nn'], [/^c(?=[eiy])/, 'SS'], [/^[kcgq]+/, 'kk'], [/^x/, 'kk SS'],
  [/^[sz]+/, 'SS'], [/^r+/, 'RR'], [/^w/, 'W'], [/^j/, 'CH'], [/^h/, ''],
];
function wordVisemes(raw) {
  const w = raw.toLowerCase().replace(/\d/g, (d) => NUMBERS[d]).replace(/[^a-z]/g, '');
  if (!w) return [];
  let codes = [];
  if (COMMON[w]) codes = COMMON[w].split(' ');
  else {
    for (let i = 0; i < w.length; ) {
      const rest = w.slice(i), seenVowel = /[aeiouy]/.test(w.slice(0, i));
      if (rest === 'e' && seenVowel) break;                                  // silent final e
      if (rest === 'ed' && seenVowel && !/[td]$/.test(w.slice(0, i))) { codes.push('DD'); break; }
      if (rest === 'es' && seenVowel && !/(s|x|z|ch|sh)$/.test(w.slice(0, i))) { codes.push('SS'); break; }
      if (rest[0] === 'y') { codes.push(...(i === 0 ? ['Y'] : rest.length === 1 && !seenVowel ? ['aa', 'I'] : ['I'])); i++; continue; }
      let hit = null;
      for (const [re, out, startOnly] of RULES) {
        if (startOnly && i > 0) continue;
        const m = re.exec(rest);
        if (m) { hit = [m[0].length, out]; break; }
      }
      if (!hit) { i++; continue; }
      if (hit[1]) codes.push(...hit[1].split(' '));
      i += hit[0];
    }
  }
  // lengths in "units" (a plain vowel is 1); the first vowel carries the stress
  let stressed = false;
  return codes.map((v, k) => {
    const vowel = VOWELS.has(v);
    const glide = vowel && ((VOWELS.has(codes[k - 1]) || VOWELS.has(codes[k + 1])));
    const seg = { v, d: vowel ? (glide ? 0.7 : 1) : v === 'PP' ? 0.6 : 0.5, w: vowel ? (stressed ? 0.78 : 1) : 1 };
    if (vowel) stressed = true;
    return seg;
  });
}

const POSITIVE = /\b(great|love|lovely|nice|awesome|amazing|fun|glad|wonderful|perfect|cool|beautiful|excited|welcome|thank|thanks|congrat|fantastic|sweet|happy|enjoy|yay|adorable|cute|exciting|delight)/i;
const LAUGH = /\b(haha|hehe|lol)/i;
const EMPATHY = /\b(sorry|understand|no worries|that's okay|totally fine|hard|tough|difficult|miss|sad|nervous|scary|lonely)/i;
const ASKING = /^(what|whats|how|hows|why|where|who|when|which|do|does|did|are|is|can|could|would|will|have|tell)$/i;
const GREETING = /^(hi|hello|hey|welcome|hiya|bye|goodbye)$/i;
const HEARTFELT = /\b(thank|thanks|sorry|glad|love|appreciate|proud|mean[st]? a lot)/i;
const COUNTING = /^(first|firstly|second|secondly|third|one|two|three|couple|few|several|both|either|options?|things|steps?|reasons?|ways)$/i;
const DELIGHT = /^(perfect|wonderful|amazing|lovely|beautiful|fantastic|awesome|please|hope|hoping|wish|congrats|congratulations|yay|great|nice|fun|glad|happy|excited|exciting|sweet)$/i;
const UNSURE = /^(maybe|perhaps|guess|depends|whatever|dunno|hmm|honestly|anyway|well)$/i;
const SELFISH = /^(i|im|ive|id|ill|my|me|myself|personally)$/i;
const YOU = /^(you|your|youre|youve|youd|youll|yourself|lets|we)$/i;
const GESTURE = { rest: 0, wave: 1, explain: 2, open: 3, heart: 4, count: 5, self: 6, together: 7, shrug: 8, flick: 9, explainL: 10, listen: 11 };
const GESTURE_NAMES = Object.keys(GESTURE);
const BEATS = ['explain', 'explainL', 'flick', 'open'];   // plain talking gestures, used when nothing more specific fits

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = src; s.crossOrigin = 'anonymous';
    s.onload = resolve; s.onerror = () => reject(new Error('Could not load ' + src));
    document.head.appendChild(s);
  });
}
let runtime = null;
function loadRive() {
  runtime ??= (globalThis.rive?.Rive ? Promise.resolve() : loadScript(RIVE_JS)).then(() => {
    const rive = globalThis.rive;
    if (!rive?.Rive) throw new Error('Rive runtime did not load');
    rive.RuntimeLoader.setWasmUrl(RIVE_WASM);
    // We use state machine inputs on purpose (simple, and what the authoring spec asks for).
    rive.Rive.suppressDeprecationWarnings = ['state-machine-inputs', 'state-machines-param'];
    return rive;
  });
  return runtime;
}

// Loudness and spectrum of a voice track. Uses LiveKit's helper for LiveKit tracks (what the
// app passes); a bare MediaStreamTrack (tests) gets a plain Web Audio analyser.
function analyse(track) {
  const opts = { fftSize: 1024, smoothingTimeConstant: 0.25 };
  const lk = globalThis.LivekitClient?.createAudioAnalyser;
  if (lk && track.mediaStreamTrack) return lk(track, opts);
  const Ctx = globalThis.AudioContext || globalThis.webkitAudioContext;
  const mst = track.mediaStreamTrack || track;
  if (!Ctx || !(mst instanceof MediaStreamTrack)) return null;
  const ctx = new Ctx(), src = ctx.createMediaStreamSource(new MediaStream([mst])), analyser = ctx.createAnalyser();
  Object.assign(analyser, opts);
  src.connect(analyser);
  ctx.resume?.().catch(() => {});
  return { analyser, cleanup: () => { src.disconnect(); ctx.close().catch(() => {}); } };
}

// Renders into `stage`. Returns the controls the call code needs. Resolves once the
// character has loaded.
export async function createFace(stage) {
  const rive = await loadRive();
  const canvas = document.createElement('canvas');
  stage.prepend(canvas);

  const inputs = {};
  const r = await new Promise((resolve, reject) => {
    const inst = new rive.Rive({
      src: RIV_URL, canvas, stateMachines: STATE_MACHINE, autoplay: true,
      layout: new rive.Layout({ fit: rive.Fit.Cover, alignment: rive.Alignment.TopCenter }),
      onLoad: () => resolve(inst),
      onLoadError: (e) => reject(new Error('Could not load mia.riv' + (e?.data ? ': ' + e.data : ''))),
    });
  });
  for (const i of r.stateMachineInputs(STATE_MACHINE) || []) inputs[i.name] = i;
  if (!Object.keys(inputs).length) console.warn(`mia.riv has no "${STATE_MACHINE}" state machine inputs; the face will not move`);
  const sent = {};
  // Set one input (missing ones are skipped; unchanged values are not re-sent).
  function put(name, v) {
    const i = inputs[name];
    if (!i) return;
    v = Math.round(v * 10) / 10;
    if (sent[name] !== v) { sent[name] = v; i.value = v; }
  }
  const fit = () => { if (canvas.clientWidth && canvas.clientHeight) r.resizeDrawingSurfaceToCanvas(); };
  fit();
  new ResizeObserver(fit).observe(canvas);

  const face = { state: 'idle', userSpeaking: false };
  let now = 0, stateAt = 0;

  // ---------------------------------------------------------------------------
  // Her voice: loudness and a rough spectrum, read from the audio as it plays here.
  // ---------------------------------------------------------------------------
  let voice = null, bins = null;
  const audio = { env: 0, voiced: 0, peak: 1e-4, level: 0, A: 0, I: 0, U: 0, E: 0, O: 0, slow: 0, beat: 0, lastBeat: -1, fake: null };
  function hear(dt) {
    let vol = 0, f1 = 500, front = 0, sib = 0;
    const an = voice?.analyser;
    if (audio.fake) ({ vol = 0, f1 = 600, front = 0.2, sib = 0 } = audio.fake);
    else if (an) {
      if (!bins || bins.length !== an.frequencyBinCount) bins = new Uint8Array(an.frequencyBinCount);
      an.getByteFrequencyData(bins);
      const hz = an.context.sampleRate / an.fftSize, span = an.maxDecibels - an.minDecibels;
      let sum = 0, lo = 0, f1sum = 0, f1w = 0, mid = 0, hi = 0, ss = 0;
      for (let i = Math.max(1, Math.floor(100 / hz)); i < bins.length && i * hz < 9000; i++) {
        if (!bins[i]) continue;
        const f = i * hz, p = 10 ** ((an.minDecibels + (bins[i] / 255) * span) / 10); // back from dB to power
        sum += p;
        if (f < 1200) { lo += p; if (f > 250) { f1sum += p * f; f1w += p; } } else if (f < 2200) mid += p; else if (f < 4000) hi += p; else ss += p;
      }
      vol = Math.sqrt(sum);
      const all = lo + mid + hi + ss + 1e-12;
      if (f1w) f1 = f1sum / f1w;
      front = (mid + hi) / all > 0.004 ? hi / (mid + hi) : 0; sib = ss / all; // front vowels (ee, eh) ring above 2.2 kHz
    }
    // loudness relative to how loud she has been lately, on a perceptual curve
    audio.peak = Math.max(vol, audio.peak * Math.exp(-dt / 5), 1e-4);
    const level = audio.fake ? vol : vol / audio.peak < 0.02 ? 0 : clamp((vol / audio.peak) ** 0.55);
    audio.level = level;
    audio.f1 = f1; audio.front = front; audio.sib = sib;
    audio.env += (level - audio.env) * ease(dt, level > audio.env ? 45 : 16);
    // "voiced" stays up through the tiny gaps inside words (t, k, p) and drops in real pauses
    audio.voiced = level > 0.14 ? 0.09 : Math.max(0, audio.voiced - dt);
    // a guess at the vowel from the spectrum, for sound that has no words
    const open = smooth(430, 760, f1), fr = smooth(0.4, 0.75, front), s = smooth(0.2, 0.5, sib);
    const k = ease(dt, 20);
    const guess = { A: open * (1 - 0.5 * fr), E: fr * open * 0.6 + fr * (1 - open) * 0.25, I: fr * (1 - open) * 0.7 + s * 0.3,
      O: (1 - fr) * (1 - open) * (f1 > 400 ? 0.6 : 0.25), U: (1 - fr) * (1 - open) * (f1 > 400 ? 0.2 : 0.6) };
    for (const v of 'AIUEO') audio[v] += (guess[v] * (1 - s * 0.7) - audio[v]) * k;
    // stressed syllables: loudness jumping above its recent average
    audio.slow += (audio.env - audio.slow) * ease(dt, 3.5);
    audio.beat = 0;
    if (audio.env - audio.slow > 0.16 && now - audio.lastBeat > 0.22) { audio.beat = clamp((audio.env - audio.slow) * 2.2, 0.3, 1); audio.lastBeat = now; }
  }

  // ---------------------------------------------------------------------------
  // Lip sync. Words queue up as visemes; the queue plays only while she is audible.
  // ---------------------------------------------------------------------------
  const lips = { queue: [], cur: null, spu: 0.1, partial: '', partialAt: 0, burst: 0, prev: null, A: 0, I: 0, U: 0, E: 0, O: 0, P: 0, F: 0, open: 0, lastTextAt: -10 };
  const speech = { newSentence: true, words: 0 };
  function sayText(chunk) {
    if (typeof chunk !== 'string' || !chunk) return;
    const text = lips.partial + chunk;
    const parts = text.split(/\s+/);
    // a chunk may stop in the middle of a word: keep the tail until the rest arrives
    lips.partial = /[\s.,!?;:…]$/.test(text) ? '' : parts.pop() || '';
    lips.partialAt = now;
    addWords(parts.filter(Boolean));
  }
  function addWords(words) {
    if (!words.length) return;
    const backlog = lips.queue.reduce((a, s) => a + s.d, 0);
    let units = 0;
    for (const word of words) {
      const segs = wordVisemes(word);
      react(word);
      if (!segs.length) continue;
      segs[0].word = word;
      for (const s of segs) { lips.queue.push(s); units += s.d; }
    }
    // Words normally arrive one by one as she says them: the time from one word to the next
    // tells how fast she talks. A whole sentence at once is played at a natural pace instead.
    if (units > 10) { lips.burst = units + backlog; lips.prev = null; }
    else {
      const p = lips.prev;
      if (p && !p.pause && now - p.at < 1.2) lips.spu = clamp(lips.spu * 0.7 + ((now - p.at) / p.units) * 0.3, 0.06, 0.16);
      lips.prev = units ? { at: now, units, pause: /[.,!?;:…]["')]?$/.test(words[words.length - 1]) } : null;
    }
    lips.lastTextAt = now;
  }
  function clearSpeech() { lips.queue.length = 0; lips.cur = null; lips.partial = ''; lips.burst = 0; lips.prev = null; speech.newSentence = true; }
  function lipSync(dt) {
    if (lips.partial && now - lips.partialAt > 0.18) { const w = lips.partial; lips.partial = ''; addWords([w]); }
    const tgt = { A: 0, I: 0, U: 0, E: 0, O: 0, P: 0, F: 0 };
    let closing = false;
    if (audio.voiced > 0) {
      const backlog = lips.queue.reduce((a, s) => a + s.d, 0);
      const hurry = lips.burst > 0 ? 1 : 1 + clamp((backlog - 4) / 8);
      let adv = (dt * hurry) / lips.spu;
      lips.burst = Math.max(0, lips.burst - adv);
      if (!lips.cur && lips.queue.length) { lips.cur = lips.queue.shift(); lips.cur.p = 0; }
      while (lips.cur && adv > 0) {
        const left = lips.cur.d - lips.cur.p;
        if (adv < left) { lips.cur.p += adv; break; }
        adv -= left;
        lips.cur = lips.queue.shift() || null;
        if (lips.cur) lips.cur.p = 0;
      }
      const loud = 0.55 + 0.45 * audio.env;
      if (lips.cur) {
        const sh = SHAPES[lips.cur.v] || {};
        const gain = VOWELS.has(lips.cur.v) ? loud * lips.cur.w : 0.75 + 0.25 * audio.env;
        for (const v in sh) tgt[v] = sh[v] * gain;
        // vowels also lean a little towards what the sound itself looks like, which hides timing slips
        if (VOWELS.has(lips.cur.v)) for (const v of 'AIUEO') tgt[v] = tgt[v] * 0.78 + audio[v] * audio.env * 0.3;
        closing = lips.cur.v === 'PP';
        if (closing) tgt.P = 1;                    // lips press together even though the sound dips
      } else {
        // sound without words: shapes guessed from the spectrum
        for (const v of 'AIUEO') tgt[v] = audio[v] * audio.env * 0.9;
      }
    } else if (face.state !== 'speaking' && now - lips.lastTextAt > 1.2) clearSpeech();
    const gate = clamp(audio.env * 4); // no sound -> mouth closes
    for (const v of 'AIUEOPF') {
      const want = v === 'P' ? tgt.P * (audio.voiced > 0 ? 1 : 0) : tgt[v] * gate;
      lips[v] += (want - lips[v]) * ease(dt, closing || v === 'P' || v === 'F' ? 55 : want > lips[v] ? 30 : 22);
    }
    lips.open = clamp(lips.A + lips.O * 0.8 + lips.E * 0.6 + lips.U * 0.4 + lips.I * 0.4);
  }

  // ---------------------------------------------------------------------------
  // Expression: a resting mood per state plus short reactions to what she says.
  // ---------------------------------------------------------------------------
  const mood = { smile: 0.25, brow: 0, soft: 0, wide: 0, joy: 0 };            // smoothed values on the face
  const pulse = { smile: 0, brow: 0, soft: 0, joy: 0 };                        // reactions, fading out
  const head = { yaw: 0, pitch: 0, roll: 0, tYaw: 0, tPitch: 0, tRoll: 0 };    // phrase-to-phrase head posture
  const nod = { x: 0, v: 0, queue: [], step(dt) { this.v += (-95 * this.x - 11 * this.v) * dt; this.x += this.v * dt; } };
  function react(word) {
    if (POSITIVE.test(word)) pulse.smile = Math.max(pulse.smile, 1);
    if (LAUGH.test(word)) { pulse.joy = 1; pulse.smile = 1; }
    if (EMPATHY.test(word)) pulse.soft = 1;
    if (/!/.test(word)) { pulse.smile = Math.max(pulse.smile, 0.7); pulse.brow = Math.max(pulse.brow, 0.6); }
    const bare = word.replace(/[^a-z']/gi, '');
    if (bare.length > 2 && bare === bare.toUpperCase()) pulse.brow = Math.max(pulse.brow, 0.8); // SHOUTED word
    gestureFor(word, bare, speech.newSentence);
    if (speech.newSentence) {
      // each sentence gets its own head posture, like people shifting as they start a new thought
      head.tYaw = rand(-0.09, 0.09); head.tRoll = rand(-0.05, 0.05); head.tPitch = rand(-0.025, 0.035);
      if (ASKING.test(bare)) pulse.brow = Math.max(pulse.brow, 0.55);
      speech.newSentence = false;
    }
    if (/\?/.test(word)) { pulse.brow = 1; head.tRoll = (Math.random() < 0.5 ? -1 : 1) * 0.085; head.tPitch = -0.02; }
    if (/[.!?…]["')]?$/.test(word)) { speech.newSentence = true; nod.v += 0.5; blinkSoon(0.25); }
    else if (/[,;:]$/.test(word)) nod.v += 0.3;
  }
  // Blinks: random, sometimes double, and with big gaze shifts and sentence ends.
  const lids = { next: 1.5, t: -1, v: 0 };
  function blinkSoon(within) { lids.next = Math.min(lids.next, now + Math.random() * within); }
  function blink(dt) {
    if (lids.t < 0 && now > lids.next) lids.t = 0;
    if (lids.t >= 0) {
      lids.t += dt;
      lids.v = lids.t < 0.06 ? lids.t / 0.06 : lids.t < 0.09 ? 1 : Math.max(0, 1 - (lids.t - 0.09) / 0.13);
      if (lids.t > 0.22) { lids.t = -1; lids.v = 0; lids.next = now + (Math.random() < 0.15 ? 0.12 : rand(2, 5.5)); }
    }
  }

  // Eyes: on you most of the time, with small saccades; away while thinking, brief glances
  // aside while talking. Angles in degrees, relative to looking straight at the camera.
  const gaze = { yaw: 0, pitch: 0, tYaw: 0, tPitch: 0, next: 0, away: false, side: 1 };
  function lookAround() {
    if (now < gaze.next) return;
    const wasAway = gaze.away;
    const s = face.state;
    if (s === 'thinking') {
      // glance away and up; come back to you for a moment now and then
      gaze.away = !wasAway || Math.random() < 0.35;
      if (gaze.away) { gaze.tYaw = gaze.side * rand(14, 24); gaze.tPitch = rand(6, 15); gaze.next = now + rand(0.9, 1.8); }
      else { gaze.tYaw = rand(-1.5, 1.5); gaze.tPitch = rand(-1, 1); gaze.next = now + rand(0.4, 0.8); }
    } else if (s === 'speaking' && !wasAway && now - stateAt > 1.2 && Math.random() < 0.22) {
      gaze.away = true; gaze.tYaw = (Math.random() < 0.5 ? -1 : 1) * rand(8, 16); gaze.tPitch = rand(-7, 3); gaze.next = now + rand(0.35, 0.8);
    } else if (s === 'idle' && !wasAway && Math.random() < 0.3) {
      gaze.away = true; gaze.tYaw = rand(-18, 18); gaze.tPitch = rand(-8, 5); gaze.next = now + rand(0.8, 2);
    } else {
      // eye contact: tiny hops between your eyes and mouth
      gaze.away = false; gaze.tYaw = rand(-2.2, 2.2); gaze.tPitch = rand(-2.4, 1.2);
      gaze.next = now + (s === 'listening' ? rand(1.2, 3.2) : rand(0.6, 2.2));
    }
    if (wasAway !== gaze.away || Math.abs(gaze.tYaw - gaze.yaw) > 9) blinkSoon(0.08);
  }

  // Listening: nods and small "mm-hm" reactions while you talk.
  const listen = { nextNod: 0, nextReact: 0 };
  function attend() {
    if (!face.userSpeaking) return;
    if (now > listen.nextNod) {
      nod.v += rand(0.9, 1.3);
      if (Math.random() < 0.4) nod.queue.push({ at: now + 0.36, v: 0.9 });
      listen.nextNod = now + rand(2.2, 4.4);
    }
    if (now > listen.nextReact) {
      if (Math.random() < 0.5) pulse.smile = Math.max(pulse.smile, 0.7); else pulse.brow = Math.max(pulse.brow, 0.5);
      listen.nextReact = now + rand(3, 6.5);
    }
  }

  function setState(s) {
    if (s === face.state) return;
    const was = face.state;
    face.state = s; stateAt = now;
    if (s === 'thinking') { gaze.side = Math.random() < 0.5 ? -1 : 1; gaze.away = false; gaze.next = now + 0.15; }
    else gaze.next = Math.min(gaze.next, now + 0.1);
    if (was === 'speaking') clearSpeech();
    if (s === 'speaking') { speech.newSentence = true; pulse.smile = Math.max(pulse.smile, 0.5); }
    if (s === 'listening' && was === 'speaking') pulse.brow = Math.max(pulse.brow, 0.35); // "your turn"
    if (s !== 'speaking') { head.tYaw = 0; head.tRoll = 0; head.tPitch = 0; }
  }
  function setUserSpeaking(v) {
    v = !!v;
    if (v === face.userSpeaking) return;
    face.userSpeaking = v;
    if (v) { listen.nextNod = now + rand(0.9, 1.8); listen.nextReact = now + rand(1.5, 3.5); }
    else if (face.state === 'listening') { nod.v += 0.8; pulse.smile = Math.max(pulse.smile, 0.5); } // "got it"
  }

  // ---------------------------------------------------------------------------
  // Hands. One gesture at a time; the .riv blends from one to the next and keeps the hands
  // gently moving in every pose. While she talks, nearly every sentence starts a gesture,
  // picked from its words (greeting -> wave, thanks -> hand on heart, numbers -> counting,
  // "I ..." -> hands to self, questions -> open hands or a shrug, ...) or, failing that, one
  // of the plain talking gestures in turn. While she listens the hands shift between two
  // quiet poses.
  // ---------------------------------------------------------------------------
  const hands = { cur: GESTURE.rest, kind: 'rest', until: 0, since: -10, waved: -100, quietFor: 0, nextIdle: 0, recent: [], strong: false,
    count: Object.fromEntries(GESTURE_NAMES.map((k) => [k, 0])), log: [] };
  function gesture(kind, seconds, strong = false) {
    if (kind !== hands.kind) { hands.count[kind]++; hands.log.push([+now.toFixed(2), kind]); if (hands.log.length > 200) hands.log.shift(); }
    hands.kind = kind; hands.cur = GESTURE[kind]; hands.until = now + seconds; hands.since = now; hands.quietFor = 0; hands.strong = strong;
    if (BEATS.includes(kind)) { hands.recent.push(kind); if (hands.recent.length > 2) hands.recent.shift(); }
  }
  // a plain talking gesture that is not one of the last two used
  function beat() { const pool = BEATS.filter((k) => !hands.recent.includes(k)); return pool[Math.floor(Math.random() * pool.length)]; }
  function gestureFor(word, bare, sentenceStart) {
    const talking = hands.cur !== GESTURE.rest && hands.cur !== GESTURE.listen;
    // words with a gesture of their own win over whatever plain gesture is running
    let kind = null, secs = 2.4;
    if (GREETING.test(bare)) { if (now - hands.waved > 20) { hands.waved = now; kind = 'wave'; secs = 2.3; } }
    else if (HEARTFELT.test(word)) kind = 'heart';
    else if (COUNTING.test(bare)) { kind = 'count'; secs = 3; }
    else if (DELIGHT.test(bare)) { kind = 'together'; secs = 2.2; }
    else if (UNSURE.test(bare)) { kind = 'shrug'; secs = 1.9; }
    if (kind && !(hands.strong && talking && now - hands.since < 1.1) && kind !== hands.kind) {
      gesture(kind, secs, true);
      if (kind === 'shrug') { head.tRoll = (Math.random() < 0.5 ? -1 : 1) * 0.1; pulse.brow = Math.max(pulse.brow, 0.7); }
      if (kind === 'heart' || kind === 'together') head.tPitch = 0.03;
      return;
    }
    const busy = hands.strong && talking && now - hands.since < 1.3;   // let a meaningful gesture read first
    if (sentenceStart) {
      if (busy || Math.random() < 0.08) return;                        // now and then a sentence goes without
      if (ASKING.test(bare)) gesture(Math.random() < 0.3 ? 'shrug' : Math.random() < 0.6 ? 'open' : beat(), rand(2.2, 3.4));
      else if (SELFISH.test(bare) && hands.kind !== 'self') gesture('self', rand(1.8, 2.6));
      else if (YOU.test(bare) && hands.kind !== 'open') gesture('open', rand(2, 3));
      else gesture(beat(), rand(2.4, 3.6));
    } else if (/[,;:]$/.test(word) && !busy && talking && now - hands.since > 0.9 && Math.random() < 0.4) {
      gesture(beat(), rand(2, 3));                                     // a new clause, a new beat
    }
  }
  function moveHands(dt) {
    hands.quietFor = audio.voiced > 0 ? 0 : hands.quietFor + dt;
    const talking = hands.cur !== GESTURE.rest && hands.cur !== GESTURE.listen;
    if (talking) {
      // hold through the short gaps between sentences; drop the hands when she really stops
      const done = now > hands.until || hands.quietFor > 0.9 || (face.state !== 'speaking' && hands.quietFor > 0.3);
      if (done) { gesture('rest', 0); hands.nextIdle = now + rand(1.5, 3); }
    } else if (now > hands.nextIdle) {
      const attentive = face.userSpeaking || face.state === 'listening' || face.state === 'thinking';
      gesture(hands.kind === 'rest' && (attentive ? Math.random() < 0.75 : Math.random() < 0.3) ? 'listen' : 'rest', 0);
      hands.nextIdle = now + rand(3, 7);
    }
  }

  const BASE = {
    idle:      { smile: 0.22, brow: 0.0,  wide: 0.0 },
    listening: { smile: 0.34, brow: 0.1,  wide: 0.12 },
    thinking:  { smile: 0.08, brow: 0.2,  wide: 0.0 },
    speaking:  { smile: 0.3,  brow: 0.04, wide: 0.04 },
  };

  // Works out this frame's pose and sends it to the state machine inputs.
  const P = {};
  function pose(t, dt) {
    const s = face.state, base = BASE[s] || BASE.idle;
    const talk = clamp(audio.env * 1.5) * (audio.voiced > 0 ? 1 : 0);
    const thinking = s === 'thinking' ? 1 : 0, listening = s === 'listening' || face.userSpeaking ? 1 : 0;

    // reactions fade; stressed syllables lift the brows and dip the head
    for (const p in pulse) pulse[p] *= Math.exp(-dt / (p === 'brow' ? 0.7 : 1.8));
    if (audio.beat && s !== 'listening') {
      nod.v += 0.38 * audio.beat;
      if (audio.beat > 0.55 && Math.random() < 0.4) pulse.brow = Math.max(pulse.brow, 0.45 * audio.beat);
    }
    while (nod.queue.length && now >= nod.queue[0].at) nod.v += nod.queue.shift().v;
    nod.step(dt);
    const want = {
      smile: clamp(base.smile + 0.6 * pulse.smile) * (1 - 0.55 * pulse.soft),
      brow: clamp(base.brow + 0.75 * pulse.brow),
      soft: pulse.soft, wide: clamp(base.wide + 0.55 * pulse.brow), joy: pulse.joy,
    };
    for (const m in mood) mood[m] += (want[m] - mood[m]) * ease(dt, m === 'brow' ? 9 : 4.5);
    const { smile, brow, soft, joy } = mood;

    // eyes
    lookAround();
    const gk = ease(dt, 26);
    gaze.yaw += (gaze.tYaw - gaze.yaw) * gk; gaze.pitch += (gaze.tPitch - gaze.pitch) * gk;

    // head (radians: yaw + = to her left, pitch + = down, roll + = towards her right shoulder)
    const hk = ease(dt, 2.6);
    head.yaw += (head.tYaw - head.yaw) * hk; head.pitch += (head.tPitch - head.pitch) * hk; head.roll += (head.tRoll - head.roll) * hk;
    const live = 1 + talk * 0.8, away = gaze.away ? 1 : 0;
    const yaw = head.yaw + drift(t, 1) * 0.035 * live + gaze.yaw * (thinking ? 0.006 : 0.0025);
    const pitch = head.pitch + drift(t, 2) * 0.018 * live + nod.x - brow * 0.03 - (thinking ? gaze.pitch * 0.005 : 0) + listening * 0.012 + talk * 0.012 * Math.sin(t * 6.3);
    const roll = head.roll + drift(t, 3) * 0.02 + listening * 0.035 + thinking * gaze.side * 0.045 * away;

    // -> state machine inputs (see the table at the top of this file)
    const pct = (v, lo = 0) => clamp(v, lo, 1) * 100;
    P.visemeA = pct(lips.A * 1.15); P.visemeI = pct(lips.I * 1.15); P.visemeU = pct(lips.U * 1.1);
    P.visemeE = pct(lips.E * 1.15); P.visemeO = pct(lips.O * 1.1);
    P.visemePP = pct(lips.P); P.visemeFF = pct(lips.F);
    P.mouthOpen = pct(lips.open);   // optional input, for simpler files that only have a jaw
    P.smile = pct((smile * (1.15 - 0.45 * lips.open) + joy * 0.4) * (1 - 0.6 * clamp(lips.U + lips.O)));
    P.blink = pct(lids.v + joy * 0.45 + Math.max(0, -gaze.pitch) * 0.012);
    P.gazeX = pct(gaze.yaw / 24, -1); P.gazeY = pct(-gaze.pitch / 15 - mood.wide * 0.15, -1);
    P.headYaw = pct(yaw / 0.17, -1); P.headPitch = pct(pitch / 0.13, -1); P.headRoll = pct(-roll / 0.2, -1);
    P.browRaise = pct(brow * 0.95 + mood.wide * 0.25 - thinking * 0.12 * (1 - away), -1);
    P.browSoft = pct(soft * 0.9 + thinking * 0.15);
    P.gesture = hands.cur;
    for (const k in P) put(k, P[k]);
  }
  function step(dt) {
    now += dt;
    hear(dt);
    lipSync(dt);
    blink(dt);
    attend();
    moveHands(dt);
    pose(now, dt);
  }

  let last = performance.now(), paused = false;
  function frame(ts) {
    requestAnimationFrame(frame);
    const dt = Math.min((ts - last) / 1000, 0.05); last = ts;
    const hidden = stage.hidden || canvas.hidden;
    if (hidden !== paused) { paused = hidden; if (hidden) r.pause(); else { r.play(); fit(); } } // nothing to show: save the battery
    if (!hidden) step(dt);
  }

  function setVoice(track) {
    voice?.cleanup();
    voice = track ? analyse(track) : null;
    if (voice?.analyser) { voice.analyser.minDecibels = -95; voice.analyser.maxDecibels = -10; } // headroom: loud speech must not clip
    audio.peak = 1e-4;
  }
  function reset() {
    setVoice(null); clearSpeech();
    face.userSpeaking = false; setState('idle');
    for (const p in pulse) pulse[p] = 0;
    hands.cur = GESTURE.rest; hands.kind = 'rest'; hands.until = 0; hands.nextIdle = 0; hands.waved = -100; hands.recent.length = 0; hands.strong = false;
  }

  // Test hooks (console): miaRive.inputs, miaRive.P (last values sent), miaRive.step(dt), ...
  window.miaRive = { rive: r, inputs, P, face, audio, lips, mood, pulse, gaze, head, hands, wordVisemes, step, gesture,
    setVoice, say: sayText, setState, setUserSpeaking };

  requestAnimationFrame((ts) => { last = ts; frame(ts); });
  return {
    canvas,
    setVoice,                 // Mia's incoming audio track (drives the mouth), or null when it goes away
    say: sayText,             // each transcription chunk Mia speaks
    setState,                 // lk.agent.state: listening | thinking | speaking
    setUserSpeaking,
    reset,
  };
}

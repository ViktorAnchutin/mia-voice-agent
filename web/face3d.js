// In-browser animated face for Mia, loaded only when "3D model" is picked.
//
// She is a puppet made from our own portrait (avatar/mia.png, served as /avatar.png): one
// WebGL shader bends the picture - head turns and nods, brows, eyelids, gaze, smile, jaw -
// and paints the inside of her mouth when it opens. No 3D model is downloaded.
//
// Lip sync: the words she says (transcript chunks) are turned into mouth shapes (visemes)
// and played back only while her audio is actually sounding, so lips follow the sounds and
// close the moment the audio stops (pauses, interruptions). When sound plays with no words
// to go with it, the shapes come from the audio spectrum instead.
// Around that: blinks, eye contact with small saccades, brows, smiles that reach the eyes,
// head motion in the rhythm of her speech, breathing, sway, and a different manner for
// idle / listening / thinking / speaking.
//
// Hand gestures: optional full-body pose pictures in web/poses/ (same framing as the portrait,
// only the arms differ; listed by /poses/index.json). Each gesture is a short chain of pictures
// (rest, two in-betweens, the gesture, a "hold" variant); a spring moves a position along the
// chain and the shader blends only the two neighbouring pictures below the collar. The head
// always comes from the portrait, so the face animation is the same whichever pose shows. With
// no pose pictures she keeps her arms as in the portrait; with no in-betweens a gesture is a
// plain blend from rest to the gesture picture.

const PORTRAIT_URL = new URL('./avatar.png', import.meta.url).href;
const POSES_URL = new URL('./poses/', import.meta.url).href;
export const MODEL_CREDIT = 'Portrait puppet: our own Mia artwork, animated by a WebGL shader in your browser';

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
  PP: {}, FF: { I: 0.14, U: 0.1 }, TH: { A: 0.14, I: 0.18 }, DD: { I: 0.24, A: 0.1 }, kk: { A: 0.24, E: 0.1 },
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
// Hand gestures (see "Hand gestures" in createFace). Tested on the last two words, lower-cased.
const G_HEART = /\b(honestly|truly|really mean|appreciate|thank|thanks|means a lot|feel|feeling|feelings|heart|care|safe|trust|promise|vulnerable)\b/i;
const G_WELCOME = /\b(hi|hello|hey|welcome|nice to meet|let's|lets|ready|together|everyone|anything|open|whatever you)\b/i;
const G_EXPLAIN = /\b(basically|here's|heres|how it works|first|second|third|next|then|step|steps|because|means|let me|explain|for example|tip|tips|option|options|profile|photo|photos|prompt|prompts|match|matches|one|two|three|four|five)\b|\d/i;
// mid = in-between pictures on the way up from the rest pose (at 1/3 and 2/3 of the move),
// hold = a slightly different take of the gesture to drift towards while it is held,
// holdT = how long it is held (s), side = which way the arm travels (for the torso's counter-shift)
const POSES = {
  'open-palm-explain': { mid: ['explain-33', 'explain-66'], hold: 'explain-hold', holdT: [1.6, 2.8], side: 1 },
  'hand-on-heart':     { mid: ['heart-33', 'heart-66'],     hold: 'heart-hold',   holdT: [2.5, 4.0], side: 1 },
  'open-arms-welcome': { mid: ['welcome-33', 'welcome-66'], hold: 'welcome-hold', holdT: [1.4, 2.4], side: 0 },
};
const REST_POSE = 'relaxed-neutral';   // if this picture exists it replaces the portrait's crossed arms as the rest pose
const ASKING = /^(what|whats|how|hows|why|where|who|when|which|do|does|did|are|is|can|could|would|will|have|tell)$/i;


// ---------------------------------------------------------------------------
// The puppet shader. For every pixel on screen it works out which pixel of the portrait
// belongs there after the head, brows, eyes and mouth have moved (all positions are in
// portrait pixels, 736 x 1120, measured on mia.png), then draws lids and mouth on top.
// ---------------------------------------------------------------------------
const IMG_W = 736, IMG_H = 1120, BODY_Y = 512, BODY_H = IMG_H - BODY_Y;   // body pictures are kept from row BODY_Y down (the seam starts at 530)
const VERT = 'attribute vec2 a; void main() { gl_Position = vec4(a, 0.0, 1.0); }';
const FRAG = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D uTex;
uniform sampler2D uPoseA, uPoseB;  // the two neighbouring body pictures being blended (rows BODY.x and below only)
uniform sampler2D uPoseC, uPoseR;  // a third picture laid over them while one gesture hands over to the next; the rest pose
uniform vec4 uPose;     // blend A -> B (0..1), poses in use (0 or 1), weight of C, unused
uniform vec2 uSharp;    // how the blend treats pixels that differ between A and B: edge (0..0.5), amount (0..1)
uniform vec4 uChest;    // body only: shoulder lift (px), hand float x, y (px), torso shift x (px)
uniform vec2 uRes;      // canvas size
uniform vec3 uFit;      // portrait -> canvas: scale, x offset, y offset
uniform vec4 uHead;     // turn (px of parallax), pitch (px), roll (rad), drop (px)
uniform vec3 uBody;     // sway (rad), breath (px), time (s)
uniform vec4 uMouth;    // opening (px), width (-1 pursed .. 1 wide), smile, teeth
uniform vec4 uEyes;     // left lid, right lid (0 open .. 1 shut), lower-lid squint, unused
uniform vec2 uGaze;     // iris shift (px)
uniform vec4 uBrow;     // left raise, right raise (px), worried tilt, unused
const vec2 IMG = vec2(736.0, 1120.0);
const vec2 BODY = vec2(BODY_Y.0, BODY_H.0);   // first row and height of the body pictures

vec3 tex(vec2 p) { return texture2D(uTex, clamp(p / IMG, 0.001, 0.999)).rgb; }
float sq(float x) { return x * x; }
mat2 turn(float a) { float c = cos(a), s = sin(a); return mat2(c, s, -s, c); }

// One eye: c = centre of the opening, hw = half width, top/bot = lid heights in the middle,
// cy = height of the corners. Returns the colour with the iris shifted and the lids drawn.
vec3 eye(vec3 col, vec2 q, vec2 c, float hw, float top, float bot, float cy, float shut, float squint) {
  float dx = (q.x - c.x) / hw;
  if (abs(dx) >= 1.0) return col;
  float yu = mix(top, cy, dx * dx), yl = mix(bot, cy, dx * dx);
  if (q.y < yu - 9.0 || q.y > yl + 2.0) return col;
  float inside = smoothstep(0.0, 5.0, min(q.y - yu, yl - q.y));
  if (inside > 0.0) col = tex(q - uGaze * inside);
  float taper = 1.0 - smoothstep(0.75, 1.0, abs(dx));
  vec3 skin = mix(tex(vec2(c.x, top - 29.0)), tex(vec2(c.x, bot + 17.0)), 0.35), lash = vec3(0.24, 0.12, 0.08); // lid colour: the skin around the eye
  // lower lid comes up a little when she smiles
  float low = yl - (yl - yu) * squint * 0.26;
  float sOn = step(0.01, squint);
  float under = smoothstep(low - 1.0, low + 1.0, q.y) * (1.0 - smoothstep(yl - 1.0, yl + 2.0, q.y));
  col = mix(col, skin * 1.03, under * sOn);
  col = mix(col, skin * 0.8, (1.0 - smoothstep(0.3, 1.8, abs(q.y - low))) * 0.4 * sOn * taper);
  // upper lid comes down: skin, with the lash line riding on its edge
  float lid = mix(yu, min(yl, low) + 1.5, shut);
  float on = step(0.004, shut);
  float v = clamp((q.y - yu) / max(lid - yu, 1.0), 0.0, 1.0);
  float cover = (1.0 - smoothstep(lid - 1.0, lid + 1.0, q.y)) * smoothstep(yu - 9.0, yu - 5.0, q.y);
  float shade = 0.90 + 0.12 * sin(3.1416 * v) - 0.05 * v;                 // rounded, like an eyeball under the lid
  shade *= 1.0 - 0.16 * (1.0 - smoothstep(0.0, 2.5, abs(q.y - yu + 2.0)));  // the crease where the lash line was
  col = mix(col, skin * shade, cover * on * smoothstep(0.0, 0.25, shut + step(yu + 5.0, q.y)));
  col = mix(col, lash, (1.0 - smoothstep(1.0, 2.8, abs(q.y - lid - 0.5))) * on * (0.3 + 0.7 * taper) * 0.9);
  return col;
}

void main() {
  vec2 p = (vec2(gl_FragCoord.x, uRes.y - gl_FragCoord.y) - uFit.yz) / uFit.x;

  // whole body: slow sway about a point far below, breathing lifts the shoulders and head
  vec2 foot = vec2(368.0, 1700.0);
  p = foot + turn(-uBody.x) * (p - foot);
  p.y += uBody.y * (1.0 - smoothstep(800.0, 1110.0, p.y));
  float chest = smoothstep(600.0, 720.0, p.y) * (1.0 - smoothstep(860.0, 1000.0, p.y));
  p.x = 368.0 + (p.x - 368.0) / (1.0 + 0.0016 * uBody.y * chest);

  // head: tilts about the neck, drops for nods, and "turns" by sliding the middle of the
  // face further than its edges
  // (the head's motion dies out down the neck, by the collar tips at y 560-600, so the shirt
  // and shoulders stay put while she nods)
  float wh = 1.0 - smoothstep(528.0, 596.0, p.y);
  vec2 neck = vec2(372.0, 600.0);
  vec2 q = neck + turn(-uHead.z * wh) * (p - neck);
  q.y -= uHead.w * wh;
  vec2 e = (q - vec2(372.0, 340.0)) / vec2(225.0, 300.0);
  float bulge = max(0.0, 1.0 - dot(e, e));
  q -= uHead.xy * bulge * sqrt(bulge) * wh;

  // loose hair (wisps on the left, ponytail on the right) lags and swings a little
  float strands = (1.0 - smoothstep(196.0, 232.0, q.x)) * smoothstep(380.0, 450.0, q.y) * (1.0 - smoothstep(520.0, 560.0, q.y))
                + smoothstep(462.0, 500.0, q.x) * smoothstep(470.0, 540.0, q.y) * (1.0 - smoothstep(556.0, 606.0, q.y));
  q.x += (sin(uBody.z * 1.7 + q.y * 0.035) * 1.3 + uHead.x * 0.18 + uHead.z * 30.0) * strands;

  // brows
  for (int i = 0; i < 2; i++) {
    float side = i == 0 ? -1.0 : 1.0;
    vec2 c = i == 0 ? vec2(295.0, 252.0) : vec2(447.0, 252.0);
    float wx = 1.0 - smoothstep(50.0, 74.0, abs(q.x - c.x));
    float wy = (1.0 - smoothstep(262.0, 275.0, q.y)) * smoothstep(196.0, 236.0, q.y);
    float lift = (i == 0 ? uBrow.x : uBrow.y) - uBrow.z * side * (q.x - c.x) / 50.0 * 5.0;
    q.y += lift * wx * wy;
  }

  // mouth: width (wide for "ee", pursed for "oo"), smiling corners and cheeks
  vec2 m = q;
  vec2 dm = (m - vec2(368.0, 455.0)) / vec2(80.0, 40.0);
  m.x = 368.0 + (m.x - 368.0) / (1.0 + uMouth.y * 0.2 * exp(-dot(dm, dm)));
  for (int i = 0; i < 2; i++) {
    float side = i == 0 ? -1.0 : 1.0;
    vec2 corner = i == 0 ? vec2(313.0, 451.0) : vec2(424.0, 450.0);
    vec2 d = (m - corner) / 27.0;
    m -= vec2(side * 3.5, -6.0) * uMouth.z * exp(-dot(d, d));
    vec2 ck = (m - vec2(368.0 + side * 78.0, 405.0)) / vec2(45.0, 32.0);
    m.y += 2.6 * uMouth.z * exp(-dot(ck, ck));
  }
  // jaw: everything below the line between the lips slides down (the lower lip all the way,
  // the chin a bit less), the upper lip lifts slightly; what opens between them is the mouth
  float mx = (m.x - 368.0);
  float line = 452.6 - 1.6 * sq(clamp(mx / 55.0, -1.0, 1.0));
  float t = m.y - line, open = uMouth.x, inner = 0.0;
  float arch = pow(max(0.0, 1.0 - sq(mx / 45.0)), 0.75);
  if (t >= 0.0) {
    float hw = 45.0 + min(t, 80.0) * 0.5;
    float h = pow(max(0.0, 1.0 - sq(mx / hw)), 0.75);
    float g = 1.0 - 0.45 * smoothstep(open + 16.0, 80.0, t) - 0.55 * smoothstep(80.0, 120.0, t);   // nothing moves from the collar down
    float st = t - open * h * g;
    inner = smoothstep(0.0, 1.6, -st);
    m.y = line + max(st, 0.0);
  } else {
    float st = t + 0.2 * open * arch * (1.0 - smoothstep(0.0, 28.0, -t));
    inner = smoothstep(0.0, 1.6, st);
    m.y = line + min(st, 0.0);
  }

  vec3 col = tex(m);
  col = eye(col, m, vec2(292.0, 323.0), 44.0, 298.0, 346.0, 327.0, uEyes.x, uEyes.z);
  col = eye(col, m, vec2(444.0, 323.0), 50.0, 296.0, 347.0, 328.0, uEyes.y, uEyes.z);

  if (inner > 0.0) {
    float gap = 1.2 * open * arch + 0.001, v = clamp((t + 0.2 * open * arch) / gap, 0.0, 1.0);
    vec3 cave = mix(vec3(0.30, 0.08, 0.09), vec3(0.42, 0.13, 0.13), v);
    float tongue = (1.0 - smoothstep(0.75, 1.0, sq(mx / 30.0) + sq((v - 0.92) / 0.5))) * smoothstep(5.0, 13.0, gap);
    cave = mix(cave, vec3(0.80, 0.37, 0.38) * (0.82 + 0.18 * v), tongue);
    float tv = min(7.5, gap * 0.45) * uMouth.w / gap;
    float teeth = (1.0 - smoothstep(tv - 0.08, tv + 0.02, v)) * (1.0 - smoothstep(0.72, 0.92, abs(mx) / 45.0)) * step(0.02, uMouth.w);
    cave = mix(cave, vec3(0.97, 0.94, 0.90) * (0.86 + 0.14 * clamp(v / max(tv, 0.01), 0.0, 1.0)), teeth);
    cave *= 0.78 + 0.22 * smoothstep(0.0, 0.16, v);   // shadow under the upper lip
    col = mix(col, cave, inner);
  }
  // body pose: below the chin the picture comes from the pose images; the head and hair above
  // always stay the portrait's, so the face moves the same in every pose. The seam runs across
  // the bare neck and the ponytail, between the chin (y 528) and the highest collar tip of any
  // pose (y 560), where all the pictures agree; down the middle of the neck it fades longer.
  if (uPose.y > 0.5) {
    float body = smoothstep(530.0, 558.0 + 30.0 * (1.0 - smoothstep(35.0, 60.0, abs(m.x - 372.0))), m.y);
    if (body > 0.0) {
      // the body's own small motion (breathing chest, shoulders following the arms); it starts
      // below the seam so the neck stays joined, and dies out at the bottom edge
      float low = smoothstep(566.0, 690.0, m.y);
      vec2 bm = m + vec2(uChest.w, uChest.x * (1.0 - smoothstep(640.0, 1110.0, m.y))) * low;
      vec2 uv = clamp((bm - vec2(0.0, BODY.x)) / vec2(IMG.x, BODY.y), 0.001, 0.999);
      vec3 a = texture2D(uPoseA, uv).rgb, b = texture2D(uPoseB, uv).rgb;
      // A and B are neighbours in the move, so this is mostly a plain fade; where they differ (an
      // arm in one, shirt in the other) the fade is a little steeper, so the arm is see-through
      // for a shorter part of it
      vec3 d = abs(a - b);
      float k = smoothstep(0.10, 0.35, max(d.r, max(d.g, d.b)));
      float w = mix(uPose.x, smoothstep(uSharp.x, 1.0 - uSharp.x, uPose.x), uSharp.y * k);
      if (abs(uChest.y) + abs(uChest.z) > 0.01) {
        // a held hand is never quite still: the arm (whatever differs from the rest pose) floats a little
        vec3 r = texture2D(uPoseR, uv).rgb;
        vec3 da = abs(a - r), db = abs(b - r);
        float arm = mix(smoothstep(0.16, 0.45, max(da.r, max(da.g, da.b))), smoothstep(0.16, 0.45, max(db.r, max(db.g, db.b))), w) * low;
        vec2 uf = clamp(uv + uChest.yz * arm / vec2(IMG.x, BODY.y), 0.001, 0.999);
        a = texture2D(uPoseA, uf).rgb; b = texture2D(uPoseB, uf).rgb;
      }
      vec3 pc = mix(a, b, w);
      if (uPose.z > 0.0) {
        vec3 c = texture2D(uPoseC, uv).rgb;
        vec3 dc = abs(pc - c);
        float kc = smoothstep(0.10, 0.35, max(dc.r, max(dc.g, dc.b)));
        pc = mix(pc, c, mix(uPose.z, smoothstep(0.15, 0.85, uPose.z), 0.6 * kc));
      }
      col = mix(col, pc, body);
    }
  }
  gl_FragColor = vec4(col, 1.0);
}`.replace('BODY_Y', BODY_Y).replace('BODY_H', BODY_H);

// Renders into `stage` (an element that already holds a canvas host). Returns the controls
// the call code needs. Resolves once the portrait has loaded.
export async function createFace(stage) {
  const createAudioAnalyser = globalThis.LivekitClient?.createAudioAnalyser;

  const canvas = document.createElement('canvas');
  stage.prepend(canvas);
  const gl = canvas.getContext('webgl', { alpha: false, antialias: false, powerPreference: 'low-power' });
  if (!gl) throw new Error('WebGL is not available');
  const U = {};
  let portrait = null, loaded = false;
  const poseImg = {}, poseTex = {};   // pose id -> picture (its body part) / GL texture ('' = the portrait)
  function upload(img, unit) {
    const tx = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, tx);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, img);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return tx;
  }
  // Only the part of a pose picture below the chin is ever shown: keep just that (less memory).
  const cropCv = document.createElement('canvas'); cropCv.width = IMG_W; cropCv.height = BODY_H;
  const cropCx = cropCv.getContext('2d');
  function bodyPart(img) {
    const w = img.naturalWidth || img.width, h = img.naturalHeight || img.height;
    cropCx.drawImage(img, 0, h * BODY_Y / IMG_H, w, h * BODY_H / IMG_H, 0, 0, IMG_W, BODY_H);
    return cropCv;
  }
  const uploadBody = (pic) => upload(pic.cut ? pic.img : bodyPart(pic.img), 5);
  // Pictures that arrive after the face is showing are uploaded one per frame, and never while
  // the arms are moving, so a gesture is not held up by an upload.
  const toUpload = [];
  function uploadWaiting() {
    if (!toUpload.length || !loaded || gesture.moving) return;
    const id = toUpload.shift();
    if (poseImg[id] && !poseTex[id]) { poseTex[id] = uploadBody(poseImg[id]); gesture.ready(); }
  }
  // Compiles the shader and uploads the portrait; run again if the browser drops the GL context.
  function setup() {
    const compile = (type, src) => {
      const sh = gl.createShader(type); gl.shaderSource(sh, src); gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error('face shader: ' + gl.getShaderInfoLog(sh));
      return sh;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, VERT)); gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, FRAG));
    gl.bindAttribLocation(prog, 0, 'a');
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error('face shader: ' + gl.getProgramInfoLog(prog));
    gl.useProgram(prog);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    for (const n of ['uRes', 'uFit', 'uHead', 'uBody', 'uMouth', 'uEyes', 'uGaze', 'uBrow', 'uTex', 'uPoseA', 'uPoseB', 'uPoseC', 'uPoseR', 'uPose', 'uSharp', 'uChest']) U[n] = gl.getUniformLocation(prog, n);
    gl.uniform1i(U.uTex, 0); gl.uniform1i(U.uPoseA, 1); gl.uniform1i(U.uPoseB, 2); gl.uniform1i(U.uPoseC, 3); gl.uniform1i(U.uPoseR, 4);
    for (const id in poseTex) delete poseTex[id];
    bound[1] = bound[2] = bound[3] = bound[4] = null;
    toUpload.length = 0;
    if (portrait) {
      upload(portrait, 0);
      poseTex[''] = upload(bodyPart(portrait), 5);
      for (const id in poseImg) poseTex[id] = uploadBody(poseImg[id]);
    }
  }
  const bound = { 1: null, 2: null, 3: null, 4: null };
  function bindPose(unit, id) {
    const tx = poseTex[id] || poseTex[''];
    if (bound[unit] === tx) return;
    gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, tx); bound[unit] = tx;
  }

  const ZOOM = 1.035; // slightly zoomed so swaying never shows an edge
  function resize() {
    const r = stage.getBoundingClientRect();
    if (!r.width || !r.height || !U.uRes) return;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr);
    gl.viewport(0, 0, canvas.width, canvas.height);
    const scale = Math.max(canvas.width / IMG_W, canvas.height / IMG_H) * ZOOM;
    gl.uniform2f(U.uRes, canvas.width, canvas.height);
    gl.uniform3f(U.uFit, scale, (canvas.width - IMG_W * scale) / 2, (canvas.height - IMG_H * scale) * 0.3);
    if (loaded) draw();
  }
  new ResizeObserver(resize).observe(stage);

  async function loadPortrait() {
    const res = await fetch(PORTRAIT_URL);
    if (!res.ok) throw new Error('portrait: HTTP ' + res.status);
    const blob = await res.blob();
    portrait = await createImageBitmap(blob).catch(() => new Promise((ok, fail) => {
      const el = new Image(); el.onload = () => ok(el); el.onerror = () => fail(new Error('portrait did not decode')); el.src = URL.createObjectURL(blob);
    }));
    // give the rest pose a moment to arrive too, so she does not show up with crossed arms and
    // then change; if it is slow she starts as the portrait and eases into it
    await Promise.race([restIn, new Promise((ok) => setTimeout(ok, 1200))]);
    setup(); resize();
    gesture.ready();
    loaded = true;
    gesture.step(0); pose(0, 0.016); draw();
    stage.classList.add('ready');
    faceShown();
  }
  // Pose pictures are optional. The rest pose loads alongside the portrait; the gesture pictures
  // follow, and their in-betweens and hold variants are fetched only once the face is showing.
  let restArrived; const restIn = new Promise((ok) => { restArrived = ok; });
  let faceShown; const shown = new Promise((ok) => { faceShown = ok; });
  async function decode(blob) {
    return createImageBitmap(blob).catch(() => new Promise((ok, fail) => {
      const el = new Image(); el.onload = () => ok(el); el.onerror = () => fail(new Error('picture did not decode')); el.src = URL.createObjectURL(blob);
    }));
  }
  async function loadPoses() {
    try {
      const res = await fetch(POSES_URL + 'index.json');
      if (!res.ok) return restArrived();
      const files = (await res.json()).poses || [];
      const load = async (id) => {
        const file = ['.webp', '.jpg', '.png'].map((ext) => id + ext).find((f) => files.includes(f));
        try {
          if (!file) return;
          const r = await fetch(POSES_URL + file);
          if (!r.ok) return;
          const img = await decode(await r.blob());
          // keep only the body part of the picture
          let pic = { img, cut: false };
          try { const part = await createImageBitmap(bodyPart(img)); img.close?.(); pic = { img: part, cut: true }; } catch { /* keep it whole, cut at upload */ }
          poseImg[id] = pic;
          if (loaded) toUpload.push(id);
        } catch { /* a missing pose just is not used */ }
        finally { if (id === REST_POSE) restArrived(); }
      };
      await Promise.all([REST_POSE, ...Object.keys(POSES)].map(load));
      gesture.ready();
      await shown;
      // a missing in-between or hold picture only shortens that gesture's chain
      for (const id of Object.keys(POSES)) if (poseImg[id]) await Promise.all([...POSES[id].mid, POSES[id].hold].map(load));
    } catch { /* no poses: arms stay as in the portrait */ }
    restArrived();
  }
  // If the browser drops the GL context (phone in the background), set everything up again.
  canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); loaded = false; });
  canvas.addEventListener('webglcontextrestored', () => { setup(); loaded = true; resize(); });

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
  const lips = { queue: [], cur: null, spu: 0.1, partial: '', partialAt: 0, burst: 0, prev: null, A: 0, I: 0, U: 0, E: 0, O: 0, open: 0, lastTextAt: -10 };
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
      // Gestures start a little before the word is heard. Words that arrive one by one are about
      // to be said, so they trigger now; in a long backlog the word triggers when its turn comes.
      const ahead = (backlog + units) * lips.spu;
      if (segs.length && ahead > 0.35) segs[0].cue = word; else gesture.word(word);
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
  function clearSpeech() { lips.queue.length = 0; lips.cur = null; lips.partial = ''; lips.burst = 0; lips.prev = null; speech.newSentence = true; gesture.stop(); }
  function lipSync(dt) {
    if (lips.partial && now - lips.partialAt > 0.18) { const w = lips.partial; lips.partial = ''; addWords([w]); }
    const tgt = { A: 0, I: 0, U: 0, E: 0, O: 0 };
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
      // queued words cue their gesture about 0.35 s before they are said: the arm takes ~0.6 s
      // and is fastest early on, so the hand lands on the word
      for (let i = -1, a = 0; i < lips.queue.length && a < 0.35 / lips.spu; i++) {
        const sg = i < 0 ? lips.cur : lips.queue[i];
        if (!sg) continue;
        if (sg.cue) { gesture.word(sg.cue); sg.cue = null; }
        a += i < 0 ? sg.d - sg.p : sg.d;
      }
      const loud = 0.55 + 0.45 * audio.env;
      if (lips.cur) {
        const sh = SHAPES[lips.cur.v] || {};
        const gain = VOWELS.has(lips.cur.v) ? loud * lips.cur.w : 0.75 + 0.25 * audio.env;
        for (const v in sh) tgt[v] = sh[v] * gain;
        // vowels also lean a little towards what the sound itself looks like, which hides timing slips
        if (VOWELS.has(lips.cur.v)) for (const v of 'AIUEO') tgt[v] = tgt[v] * 0.78 + audio[v] * audio.env * 0.3;
        closing = lips.cur.v === 'PP';
      } else {
        // sound without words: shapes guessed from the spectrum
        for (const v of 'AIUEO') tgt[v] = audio[v] * audio.env * 0.9;
      }
    } else if (face.state !== 'speaking' && now - lips.lastTextAt > 1.2) clearSpeech();
    const gate = clamp(audio.env * 4); // no sound -> mouth closes
    for (const v of 'AIUEO') {
      const want = tgt[v] * gate;
      lips[v] += (want - lips[v]) * ease(dt, closing ? 55 : want > lips[v] ? 30 : 22);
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
    if (speech.newSentence) {
      // each sentence gets its own head posture, like people shifting as they start a new thought
      head.tYaw = rand(-0.09, 0.09); head.tRoll = rand(-0.05, 0.05); head.tPitch = rand(-0.025, 0.035);
      if (ASKING.test(bare)) pulse.brow = Math.max(pulse.brow, 0.55);
      speech.newSentence = false;
      gesture.inhale = 1;                                                    // a breath in before the new sentence (chest only)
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
    } else if (s === 'speaking' && !wasAway && now - stateAt > 1.2 && gesture.to !== 'hand-on-heart' && Math.random() < 0.22) {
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

  // ---------------------------------------------------------------------------
  // Hand gestures. Each gesture is a chain of pose pictures: the rest pose (position 0), two
  // in-betweens (1, 2), the gesture itself (3) and a "hold" variant of it (4). The arms have a
  // position `s` on that chain, pulled towards a target by a critically damped spring, so every
  // move starts and ends softly, can be turned round at any moment without a jump, and only ever
  // blends two neighbouring pictures. While a gesture is held the hand shifts now and then to the
  // hold variant and back and floats a little, so the hands are never frozen. Going from one gesture to another, the old
  // one sinks to its first in-between and the new one rises from there (no full stop at rest).
  // A trigger word starts a gesture a little before it is heard; only while she talks.
  //   hand-on-heart      empathy, sincerity, thanks
  //   open-arms-welcome  greetings, enthusiasm, invitations, "!"
  //   open-palm-explain  explaining, steps, numbers; sometimes on a long plain sentence
  // At most one gesture per sentence.
  // ---------------------------------------------------------------------------
  const calm = !!globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const easeInOut = (u) => u * u * (3 - 2 * u);
  // does `re` match in `text` so that the match reaches into its last `n` characters (the newest word)?
  const hits = (re, text, n) => {
    const g = new RegExp(re.source, 'gi');
    for (let m; (m = g.exec(text)); ) { if (m.index + m[0].length > text.length - n) return true; if (!m[0].length) g.lastIndex++; }
    return false;
  };
  // spring stiffness (1/s): up ~0.6 s, down ~0.8 s, interrupted ~0.5 s, handing over to another gesture, shifting within a hold
  const W = calm ? { up: 5, down: 5, stop: 6, over: 6, hold: 3.5 } : { up: 9.5, down: 7, stop: 10, over: 11, hold: 5.5 };
  const gesture = {
    rest: '', restFade: 1,                // '' = the portrait as it is; restFade < 1 while the rest pose eases in over it
    cur: null, old: null, pend: null,     // the gesture showing, the one it is taking over from, the one waiting to take over
    A: '', B: '', C: '',                  // pictures to draw this frame (see step)
    have: false, startAt: -10, reachAt: -10, holdUntil: 0, restAt: -10, wanderAt: 0, last: null, cued: true, reached: true,
    bob: { x: 0, v: 0 }, inhale: 0,
    words: 0, done: false, sentences: 0, lastFallback: -2, prev: '', turnWords: 0, turns: 0,
    get moving() { return !!(this.cur || this.old) || this.restFade < 1; },
    get to() { return this.pend || (this.cur && this.cur.target > 0 ? this.cur.id : this.rest); },   // the pose she is in or heading for
    get s() { return this.cur ? this.cur.s : 0; },
    get v() { return this.cur ? this.cur.v : 0; },
    get chain() { return this.cur ? this.cur.fr.map((f) => f.id + '@' + f.at) : []; },
    get weights() { return { A: this.A, B: this.B, C: this.C, f: P.pose[0], c: P.pose[2] }; },
    // pose pictures have arrived (called again for every picture that comes in later)
    ready() {
      this.have = Object.keys(POSES).some((id) => poseTex[id]);
      if (!loaded && poseTex[REST_POSE]) { this.rest = REST_POSE; this.restFade = 1; }   // nothing shown yet: start in it
    },
    // the chain of pictures for a gesture, from what has loaded: a missing in-between or hold
    // picture is simply left out (with none, it is a plain blend from rest to the gesture)
    make(id) {
      const def = POSES[id], fr = [{ id: this.rest, at: 0 }];
      if (this.rest === REST_POSE) def.mid.forEach((m, i) => { if (poseTex[m]) fr.push({ id: m, at: i + 1 }); });
      fr.push({ id, at: 3 });
      if (poseTex[def.hold]) fr.push({ id: def.hold, at: 4 });
      return { id, fr, first: fr[1].at, max: fr[fr.length - 1].at, side: def.side, s: 0, v: 0, target: 3, w: W.up };
    },
    spring(c, dt) {
      for (let n = Math.max(1, Math.ceil(dt * 90)), h = dt / n; n > 0; n--) {
        c.v += (c.w * c.w * (c.target - c.s) - 2 * c.w * c.v) * h;
        c.s += c.v * h;
        if (c.s < 0) { c.s = 0; c.v = Math.max(c.v, 0); } else if (c.s > c.max) { c.s = c.max; c.v = Math.min(c.v, 0); }
      }
    },
    enter(id) {
      const [a, b] = POSES[id].holdT, c = this.cur;
      if (c && c.id === id) { c.target = Math.max(c.target, 3); c.w = W.up; this.pend = null; }   // same gesture again: back up from wherever the arms are
      else if (c) { this.pend = id; c.target = 0; c.w = W.over; }                                  // another gesture: hand over on the way down
      else this.cur = this.make(id);
      this.startAt = now; this.holdUntil = now + 0.6 + rand(a, b); this.last = id; this.done = true;
      this.cued = false; this.reached = false;
    },
    // the face joins in half-way up, so that it peaks together with the hands
    cue(id) {
      blinkSoon(0.2);
      if (id === 'open-palm-explain') {
        pulse.brow = Math.max(pulse.brow, 0.4); head.tRoll = 0.04;
        gaze.away = true; gaze.tYaw = -10; gaze.tPitch = -4; gaze.next = now + 0.3;   // a glance at the hand
      } else if (id === 'hand-on-heart') {
        pulse.soft = Math.max(pulse.soft, 0.8); pulse.brow = Math.max(pulse.brow, 0.3); head.tRoll = 0.05;
        if (gaze.away) gaze.next = now;                                               // eyes back on you
        nod.queue.push({ at: now + 0.45, v: 0.35 });
      } else {
        pulse.smile = Math.max(pulse.smile, 0.8); pulse.joy = Math.max(pulse.joy, 0.45); pulse.brow = Math.max(pulse.brow, 0.6);
        head.tPitch = -0.02;
      }
    },
    release(w = W.down) { this.pend = null; if (this.cur && this.cur.target > 0) { this.cur.target = 0; this.cur.w = w; } },
    stop() { this.release(W.stop); if (this.cur) this.cur.w = Math.max(this.cur.w, W.stop); },   // interrupted, or her audio ended
    reset() { this.stop(); this.turns = 0; this.turnWords = 0; this.last = null; this.words = 0; this.done = false; this.prev = ''; },
    state(s, was) {
      if (was === 'speaking') { if (this.turnWords) this.turns++; this.turnWords = 0; this.words = 0; this.done = false; this.prev = ''; }
      if (s !== 'speaking' && s !== 'thinking') this.release();
    },
    play(id) { if (!POSES[id] || !poseTex[id] || this.restFade < 1) return false; this.enter(id); return true; },   // test hook
    // every word she says, shortly before it is heard
    word(raw) {
      if (!this.have || face.userSpeaking) return;
      const bare = raw.toLowerCase().replace(/[^a-z0-9' ]/g, '');
      const two = (this.prev + ' ' + bare).trim(), n = bare.length;
      this.prev = bare; this.words++; this.turnWords++;
      const end = /[.!?…]["')]?$/.test(raw);
      const empathy = n > 0 && hits(EMPATHY, two, n);
      let id = null, sure = false;
      if (!n) id = null;
      else if (empathy || hits(G_HEART, two, n)) { id = 'hand-on-heart'; sure = empathy && this.turnWords <= 3; }  // a reply that opens with "I'm so sorry…"
      else if (hits(G_WELCOME, two, n) || POSITIVE.test(bare) || /!/.test(raw)) id = 'open-arms-welcome';
      else if (hits(G_EXPLAIN, two, n) || (bare === 'so' && this.words === 1)) id = 'open-palm-explain';   // "So, …" opens an explanation
      else if (this.words === 9 && !this.done && this.sentences - this.lastFallback >= 2) {
        this.lastFallback = this.sentences;                                 // a long plain sentence, every other one at most
        if (Math.random() < 0.35 / 0.8) id = 'open-palm-explain';
      }
      if (this.turns === 0 && this.turnWords === 1 && poseTex['open-arms-welcome']) { id = 'open-arms-welcome'; sure = true; } // her very first words
      if (id && poseTex[id] && this.restFade >= 1 && !(calm && id === 'open-palm-explain')) {
        const c = this.cur, same = c && c.id === id && !this.pend;
        if (same && c.target > 0) this.holdUntil = Math.min(Math.max(this.holdUntil, now + 1.2), this.startAt + 5);  // still on the subject: keep holding
        else if (same && c.s > 0.8 && (!this.done || sure)) this.enter(id);                        // on its way down: bring it back up
        else if (!same && (!this.done || sure)) {
          // a gesture already up may hand over to another one once it has been seen for a moment
          const busy = this.old || this.pend || (c ? !this.reached || now - this.reachAt < 0.8 : now - this.restAt < 0.6);
          const tiny = end && this.words < 4;                               // "Got it." needs no hands
          const again = !c && id === this.last && !(id === 'hand-on-heart' && empathy);
          if (sure || (!busy && !tiny && !again && Math.random() < (calm ? 0.4 : 0.8))) this.enter(id);
        }
      }
      if (end) {
        // hands come down with the end of the sentence, but stay up for at least a second
        if (this.cur && this.cur.target > 0 && this.startAt < now) this.holdUntil = Math.min(this.holdUntil, Math.max(now + 0.5, (this.reached ? this.reachAt : this.startAt + 0.6) + 1.0));
        this.sentences++; this.words = 0; this.done = false;
      }
    },
    step(dt) {
      // the rest pose arrived after she was already showing: ease into it
      if (!this.cur && !this.old && this.rest !== REST_POSE && poseTex[REST_POSE]) { this.rest = REST_POSE; this.restFade = loaded ? 0 : 1; }
      if (this.restFade < 1) this.restFade = Math.min(1, this.restFade + dt / (calm ? 0.8 : 0.6));
      let c = this.cur;
      if (c && this.pend && !this.old && c.s < c.first) {
        // the old gesture is down to its first in-between: the new one starts rising under it
        this.old = c;
        c = this.cur = this.make(this.pend); c.v = 0.5 * Math.abs(this.old.v);
        this.pend = null;
      }
      const o = this.old;
      if (o) { o.target = 0; this.spring(o, dt); if (o.s < 0.004 && Math.abs(o.v) < 0.05) this.old = null; }
      if (c) {
        this.spring(c, dt);
        if (c.target > 0) {
          if (!this.cued && c.s >= 1.5) { this.cued = true; this.cue(c.id); }
          if (!this.reached && c.s >= 2.9) {             // arrived: a small settle through the head and shoulders
            this.reached = true; this.reachAt = now; this.wanderAt = now + rand(0.7, 1.3);
            nod.v += 0.2; this.bob.v += 24;
          }
          if (this.reached && now > this.holdUntil) this.release();
          else if (this.reached && c.max > 3 && now > this.wanderAt) {
            // holding: every second or two the hand shifts to the hold variant or back, a small
            // unhurried beat (lingering half-way between the two would show both); the float in
            // body() keeps it alive in between
            c.target = c.target > 3.4 ? 3 + rand(0, 0.05) : 4 - rand(0, 0.05);
            c.w = W.hold; this.wanderAt = now + rand(1.1, 2.0);
          }
        } else if (!this.pend && c.s < 0.004 && Math.abs(c.v) < 0.05) { this.cur = c = null; this.restAt = now; }
      }
      // what to draw: the two pictures either side of the position, and how far between them
      let f = 0, lo = 0.2, amt = 0.8;
      this.A = this.B = this.C = this.rest;
      if (this.restFade < 1) { this.A = ''; f = easeInOut(this.restFade); amt = 1; }
      else if (c) {
        let i = 0;
        while (i < c.fr.length - 2 && c.s > c.fr[i + 1].at) i++;
        const a = c.fr[i], b = c.fr[i + 1], span = b.at - a.at;
        this.A = a.id; this.B = b.id; f = clamp((c.s - a.at) / span);
        if (span > 1) { lo = 0.3; amt = 1; }             // in-betweens missing: far-apart pictures, so switch the arm quickly rather than ghost it
        else if (b.at > 3) { lo = 0.3; amt = 1; }        // the hold variant: the hand shifts over in a moment, like a small beat, rather than lingering half-way
      }
      // handing over: the old gesture's first in-between fades out over the new gesture's pictures
      const cw = this.old ? clamp(this.old.s / this.old.first) : 0;
      if (this.old) this.C = this.old.fr[1].id;
      P.pose[0] = f; P.pose[1] = this.rest || c || this.old ? 1 : 0; P.pose[2] = cw;
      P.sharp[0] = lo; P.sharp[1] = amt;
    },
    // the body's own small motion (below the neck only): chest breathing, shoulders that follow
    // the arms' speed, a settle on arrival, and a held hand that floats a little
    body(t, dt, breath) {
      const c = this.cur, v = (c ? c.v : 0) + (this.old ? this.old.v : 0);
      const b = this.bob;
      b.v += (-180 * b.x - 14 * b.v) * dt; b.x += b.v * dt;
      this.inhale *= Math.exp(-dt / 0.6);
      const up = c ? smooth(2.2, 3, c.s) : 0, k = calm ? 0.5 : 1;
      P.chest[0] = breath * 1.2 + 0.6 * this.inhale * (1 - this.inhale) * 4 + (1.5 * clamp(v / 9, -1, 1) - b.x) * k;
      P.chest[1] = up * k * (0.9 * Math.sin(t * 2.5) + 0.5 * Math.sin(t * 1.37 + 1.3));
      P.chest[2] = up * k * (0.9 * Math.sin(t * 2.9 + 0.7) + 0.5 * Math.sin(t * 1.61 + 2.1));
      P.chest[3] = c ? 0.8 * clamp(c.v / 9, -1, 1) * c.side * k : 0;
    },
  };

  function setState(s) {
    if (s === face.state) return;
    const was = face.state;
    face.state = s; stateAt = now;
    gesture.state(s, was);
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

  // Everything that sets bones and morphs for one frame.
  const BASE = {
    idle:      { smile: 0.22, brow: 0.0,  wide: 0.0 },
    listening: { smile: 0.34, brow: 0.1,  wide: 0.12 },
    thinking:  { smile: 0.08, brow: 0.2,  wide: 0.0 },
    speaking:  { smile: 0.3,  brow: 0.04, wide: 0.04 },
  };

  // Works out this frame's pose: the numbers the shader needs.
  const P = { head: [0, 0, 0, 0], body: [0, 0, 0], mouth: [0, 0, 0, 0], eyes: [0, 0, 0, 0], gaze: [0, 0], brow: [0, 0, 0, 0], pose: [0, 0, 0, 0], sharp: [0.2, 0.8], chest: [0, 0, 0, 0] };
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
    const breath = Math.sin(t * 1.55), live = 1 + talk * 0.8, away = gaze.away ? 1 : 0;
    const yaw = head.yaw + drift(t, 1) * 0.035 * live + gaze.yaw * (thinking ? 0.006 : 0.0025);
    const pitch = head.pitch + drift(t, 2) * 0.018 * live + nod.x - brow * 0.03 - (thinking ? gaze.pitch * 0.005 : 0) + listening * 0.012 + talk * 0.012 * Math.sin(t * 6.3);
    const roll = head.roll + drift(t, 3) * 0.02 + listening * 0.035 + thinking * gaze.side * 0.045 * away;

    P.head = [yaw * 115, pitch * 105, roll * 0.75, pitch * 55 + lips.open * 1.2];
    P.body = [drift(t * 0.8, 6) * 0.0045 + yaw * 0.012, breath * 1.7 + 0.4, t];
    gesture.body(t, dt, breath);
    // mouth: the five vowel shapes become jaw opening, lip width and how much teeth show
    P.mouth = [
      30 * lips.A + 23 * lips.O + 15 * lips.E + 8 * lips.I + 9 * lips.U,
      clamp(0.75 * lips.I + 0.55 * lips.E + 0.1 * lips.A - 0.75 * lips.O - 1.15 * lips.U + thinking * -0.12 * (1 - talk), -1, 1),
      clamp(smile * (1.15 - 0.45 * lips.open) + joy * 0.4) * (1 - 0.6 * clamp(lips.U + lips.O)),
      clamp(0.35 + 1.2 * lips.I + 1.0 * lips.E + 0.5 * lips.A - lips.O - 1.5 * lips.U),
    ];
    const lid = clamp(lids.v + joy * 0.45 + Math.max(0, -gaze.pitch) * 0.012 - mood.wide * 0.0);
    P.eyes = [lid, lid, clamp(smile * 0.85 + joy - mood.wide * 0.6), 0];
    P.gaze = [gaze.yaw * 0.24, -gaze.pitch * 0.22 - mood.wide * 0.6];
    const raise = brow * 9 + smile * 1.5 + mood.wide * 2 - soft * 1;
    P.brow = [raise, raise, soft * 0.9 + thinking * 0.15, 0];
  }
  function draw() {
    gl.uniform4fv(U.uHead, P.head); gl.uniform3fv(U.uBody, P.body); gl.uniform4fv(U.uMouth, P.mouth);
    gl.uniform4fv(U.uEyes, P.eyes); gl.uniform2fv(U.uGaze, P.gaze); gl.uniform4fv(U.uBrow, P.brow);
    bindPose(1, gesture.A); bindPose(2, gesture.B); bindPose(3, gesture.C); bindPose(4, gesture.rest);
    gl.uniform4fv(U.uPose, P.pose); gl.uniform2fv(U.uSharp, P.sharp); gl.uniform4fv(U.uChest, P.chest);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }
  function step(dt) {
    now += dt;
    hear(dt);
    lipSync(dt);
    blink(dt);
    attend();
    gesture.step(dt);
    pose(now, dt);
  }

  let last = performance.now(), frames = 0, fpsAt = last, fps = 0;
  function frame(ts) {
    requestAnimationFrame(frame);
    const dt = Math.min((ts - last) / 1000, 0.05); last = ts;
    if (!loaded || stage.hidden || canvas.hidden) return; // nothing to show: save the battery
    uploadWaiting();
    step(dt);
    draw();
    if (++frames >= 30) { fps = (frames * 1000) / (ts - fpsAt); frames = 0; fpsAt = ts; }
  }

  function setVoice(track) {
    voice?.cleanup();
    voice = track && createAudioAnalyser ? createAudioAnalyser(track, { fftSize: 1024, smoothingTimeConstant: 0.25 }) : null;
    if (voice?.analyser) { voice.analyser.minDecibels = -95; voice.analyser.maxDecibels = -10; } // headroom: loud speech must not clip
    audio.peak = 1e-4;
  }
  function reset() {
    setVoice(null); clearSpeech();
    face.userSpeaking = false; setState('idle');
    for (const p in pulse) pulse[p] = 0;
    gesture.reset();
  }

  // Test hooks (console): feed a fake voice track, speak fake words, set a state, step by hand.
  window.miaFeed = (mediaStreamTrack) => setVoice(new LivekitClient.LocalAudioTrack(mediaStreamTrack));
  window.miaSay = sayText;
  window.miaFace = face;
  window.miaStep = (dt = 0.033) => {
    if (loaded) { uploadWaiting(); step(dt); draw(); }
    const r2 = (v) => +v.toFixed(2);
    return { mouth: { aa: r2(lips.A), ih: r2(lips.I), ou: r2(lips.U), ee: r2(lips.E), oh: r2(lips.O) },
      mood: Object.fromEntries(Object.entries(mood).map(([k, v]) => [k, r2(v)])), viseme: lips.cur?.v || null, blink: r2(lids.v),
      gaze: [r2(gaze.yaw), r2(gaze.pitch)], nod: r2(nod.x), state: face.state };
  };
  // miaDebug.gesture shows the arms' state (s, v, chain, weights); miaDebug.play('hand-on-heart') forces a gesture
  window.miaDebug = { audio, lips, mood, pulse, gaze, head, nod, P, gesture, poseTex, wordVisemes, setState, setUserSpeaking, draw, play: (id) => gesture.play(id), get fps() { return fps; } };

  loadPoses();
  await loadPortrait();
  requestAnimationFrame((ts) => { last = ts; fpsAt = ts; frame(ts); });
  return {
    canvas,
    setVoice,                 // Mia's incoming audio track (drives the mouth), or null when it goes away
    say: sayText,             // each transcription chunk Mia speaks
    setState,                 // lk.agent.state: listening | thinking | speaking
    setUserSpeaking,
    reset,
  };
}

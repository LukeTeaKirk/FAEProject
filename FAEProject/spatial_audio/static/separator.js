/* Voice separator: one mixed channel in, four voices out, then a seat for each.
   Real separation runs on this computer (see spatial_audio/separation.py). The demo mix also has a saved result,
   so the page and the guided tour work instantly, and still work on a computer without the speech runtime.
   Shares the state declared in app.js (people, selected, focusId, files, draw, defaults) and uses Live and Call. */
const Separator = (() => {
  const $ = s => document.querySelector(s);
  const DEMO_MIX = '/static/voices/four-demo-voices-mono.wav';
  const SAVED = id => `/static/voices/separated/${id}.wav`;
  const IDS = ['aarav', 'diya', 'kabir', 'meera'];
  const MAX_SECONDS = 15, RATE = 48000;
  let clarity = 'strict', mix = null, demo = true, named = false, voices = [], urls = [], busy = false, runtime = null, ticker = 0;

  const say = (text, bad = false) => { const s = $('#split-status'); s.textContent = text; s.classList.toggle('bad', bad); };
  const step = n => document.querySelectorAll('.split-steps li').forEach((li, i) => { li.classList.toggle('on', i + 1 === n); li.classList.toggle('done', i + 1 < n); });
  const file = (blob, name) => new File([blob], name, { type: 'audio/wav' });

  // The browser itself reads the recording (any format it can play) and gives us one mono channel at 48 kHz.
  async function prepare(source) {
    const context = new OfflineAudioContext(1, 1, RATE);
    const audio = await context.decodeAudioData(await source.arrayBuffer());
    if (!audio.length || audio.length > MAX_SECONDS * RATE) throw new Error(`Choose a recording between a moment and ${MAX_SECONDS} seconds long.`);
    const mono = new Float32Array(audio.length);
    for (let c = 0; c < audio.numberOfChannels; c++) {
      const x = audio.getChannelData(c);
      for (let i = 0; i < mono.length; i++) mono[i] += x[i] / audio.numberOfChannels;
    }
    const pcm = new DataView(new ArrayBuffer(mono.length * 2));
    mono.forEach((x, i) => pcm.setInt16(i * 2, Math.round(Math.max(-1, Math.min(1, x)) * 32767), true));
    return pcm.buffer;
  }

  // A small picture of each voice (loudness over time), so you can see who speaks when.
  async function drawWave(canvas, blob, color) {
    try {
      const audio = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await blob.arrayBuffer());
      const x = audio.getChannelData(0), w = canvas.width, h = canvas.height, step = Math.floor(x.length / w) || 1, g = canvas.getContext('2d');
      g.clearRect(0, 0, w, h); g.fillStyle = color;
      for (let i = 0; i < w; i++) {
        let peak = 0;
        for (let j = i * step; j < (i + 1) * step && j < x.length; j++) peak = Math.max(peak, Math.abs(x[j]));
        const bar = Math.max(2, Math.min(1, peak * 2.4) * h);
        g.fillRect(i, (h - bar) / 2, 1, bar);
      }
    } catch (e) { /* the picture is only a help; the player still works */ }
  }

  function clearResults() {
    document.querySelectorAll('#split-tracks audio').forEach(a => a.pause());
    $('#split-tracks').replaceChildren();
    urls.forEach(u => URL.revokeObjectURL(u)); urls = []; voices = [];
    $('#split-results').hidden = true;
  }

  function setMix(blob, name, isDemo) {
    clearResults(); mix = blob; demo = isDemo; named = false;
    const player = $('#split-mix'); player.pause(); if (player.dataset.url) URL.revokeObjectURL(player.dataset.url);
    player.dataset.url = URL.createObjectURL(blob); player.src = player.dataset.url;
    $('#split-source-label').textContent = isDemo ? 'Demo mix: four people talking at once, 10 seconds, all in one channel.' : `${name} (one channel).`;
    $('#split-saved').hidden = !isDemo; $('#split-run').disabled = false;
    say(isDemo ? 'Press play to hear the mix, then separate it.' : 'Ready. Separation takes about 15 seconds.'); step(1);
  }

  async function loadDemoMix() {
    const r = await fetch(DEMO_MIX); setMix(await r.blob(), 'Demo mix', true);
  }

  async function savedResult() {
    return Promise.all(IDS.map(async id => file(await (await fetch(SAVED(id))).blob(), `Separated-${id}.wav`)));
  }

  function show(tracks, note, names) {
    clearResults(); voices = tracks;
    const colors = defaults().map(p => p.color);
    tracks.forEach((track, i) => {
      const row = document.createElement('div'); row.className = 'split-track';
      const dot = document.createElement('span'); dot.className = 'split-dot'; dot.style.background = colors[i]; dot.textContent = i + 1;
      const label = document.createElement('strong'); label.textContent = names[i];
      const canvas = document.createElement('canvas'); canvas.width = 420; canvas.height = 44; canvas.setAttribute('aria-hidden', 'true');
      const player = document.createElement('audio'); player.controls = true; player.setAttribute('aria-label', names[i]);
      player.src = URL.createObjectURL(track); urls.push(player.src);
      player.onplay = () => document.querySelectorAll('#split-tracks audio, #split-mix').forEach(o => { if (o !== player) o.pause(); });
      row.append(dot, label, canvas, player); $('#split-tracks').append(row);
      drawWave(canvas, track, '#4d7a68');
    });
    $('#split-note').textContent = note;
    $('#split-results').hidden = false; step(3);
    $('#split-results').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'nearest' });
  }

  async function checkRuntime() {
    if (runtime) return runtime;
    try { runtime = await (await fetch('/api/separate/status')).json(); } catch (e) { runtime = { runtime: false }; }
    return runtime;
  }

  async function run(useSaved) {
    if (busy || !mix) return;
    busy = true; clearResults(); step(2);
    $('#split-run').disabled = true; $('#split-saved').disabled = true; $('#split-file').disabled = true; $('#split-demo').disabled = true;
    $('#split-progress').hidden = false;
    const t0 = performance.now();
    const seatNames = ['Aarav', 'Diya', 'Kabir', 'Meera'], plain = [1, 2, 3, 4].map(n => `Voice ${n}`);
    let names = plain; named = false;
    try {
      if (!['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) throw new Error('Open Roundtable on localhost to process audio on this computer.');
      const status = await checkRuntime();
      if (demo && (useSaved || !status.runtime)) {
        say('Loading the saved result…');
        names = seatNames; named = true;
        show(await savedResult(), status.runtime || useSaved
          ? 'Saved result of the same model on this demo mix, at Strict clarity. Some of each voice still leaks into the others: these are estimates.'
          : 'Live separation is not installed on this computer, so this is the saved result of the same model on this demo mix, at Strict clarity. Estimates: some of each voice still leaks into the others.', names);
        say('Four voices ready. Listen to each one, then place them around the table.');
        return;
      }
      if (!status.runtime) throw new Error('Separating your own recording needs the speech runtime. In a terminal, run: .venv/bin/python -m pip install -r requirements-separator.txt, then restart Roundtable.');
      say(status.model_cached ? 'Reading your recording…' : 'Reading your recording… the first run also downloads a 62 MB speech model.');
      const pcm = await prepare(mix);
      ticker = setInterval(() => say(`Listening for four voices… ${Math.round((performance.now() - t0) / 1000)} s`), 500);
      const response = await fetch('/api/separate', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream', 'X-Sample-Rate': String(RATE), 'X-Strictness': clarity }, body: pcm });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Separation failed.');
      if (result.tracks?.length !== 4) throw new Error('The separator returned incomplete audio.');
      const tracks = result.tracks.map((b64, i) => file(Uint8Array.from(atob(b64), c => c.charCodeAt(0)), `Voice-${i + 1}.wav`));
      show(tracks, `Estimated by an AI model on this computer (${clarity} clarity). When people overlap, some of each voice still leaks into the others, and the order of the four voices is arbitrary.`, names);
      say(`Four voices ready (${Math.round((performance.now() - t0) / 1000)} s). Listen to each one, then place them around the table.`);
    } catch (error) {
      clearResults(); step(1);
      say(error.name === 'EncodingError' ? 'This browser could not read that recording. Try a WAV or MP3 file.' : error.message, true);
    } finally {
      clearInterval(ticker); busy = false;
      $('#split-progress').hidden = true;
      $('#split-run').disabled = $('#split-saved').disabled = $('#split-file').disabled = $('#split-demo').disabled = false;
    }
  }

  // Put the four voices at the table. The studio plays them like any other four voices.
  async function place() {
    if (!voices.length) return;
    if (Call.active) { say('Leave your live call in the studio before loading these voices.', true); return; }
    document.querySelectorAll('#split-tracks audio, #split-mix').forEach(a => a.pause());
    Live.stop();
    people = defaults().map((p, i) => named ? { ...p, volume: 1 } : { ...p, name: `Voice ${i + 1}`, initials: 'V' + (i + 1), volume: 1 });
    files.clear();
    people.forEach((p, i) => files.set(p.id, voices[i]));
    selected = people[0].id; focusId = null;
    source = 'speech'; $('#source-select').value = 'speech';
    if (!spatial) $('[data-mode="spatial"]').click();
    if (typeof invalidate === 'function') invalidate();
    draw();
    $('[data-page="studio"]').click();
    $('#live-status').textContent = 'The four separated voices are at the table. Drag them around. Press ↺ to bring back the original voices.';
    await Live.start();
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('#split-demo').onclick = () => loadDemoMix().catch(() => say('Could not load the demo mix.', true));
    $('#split-file').onchange = e => { const f = e.target.files[0]; if (f) setMix(f, f.name, false); e.target.value = ''; };
    const hints = { natural: 'Natural: the most natural sound, but the most of the other voices stays in.', clear: 'Clear: a balance between the two.',
      strict: 'Strict: the least of the other voices stays in, and a voice is hushed while its speaker pauses.' };
    document.querySelectorAll('[data-clarity]').forEach(b => b.onclick = () => {
      clarity = b.dataset.clarity;
      document.querySelectorAll('[data-clarity]').forEach(o => o.classList.toggle('selected', o === b));
      $('#split-clarity-hint').textContent = hints[clarity];
    });
    $('#split-run').onclick = () => run(false);
    $('#split-saved').onclick = () => run(true);
    $('#split-send').onclick = place;
    $('#split-again').onclick = () => { const p = $('#split-mix'); document.querySelectorAll('#split-tracks audio').forEach(a => a.pause()); p.currentTime = 0; p.play(); };
    const goto = $('#goto-split'); if (goto) goto.onclick = () => $('[data-page="separation"]').click();
    document.querySelectorAll('[data-page]').forEach(b => b.addEventListener('click', () => {
      if (b.dataset.page !== 'separation') document.querySelectorAll('#split-tracks audio, #split-mix').forEach(a => a.pause());
    }));
    loadDemoMix().catch(() => {});
  });

  // The guided tour uses these: the demo mix as one file, and the four saved separated voices as four files.
  return { demoMix: async () => file(await (await fetch(DEMO_MIX)).blob(), 'demo-mix.wav'), saved: savedResult, IDS };
})();

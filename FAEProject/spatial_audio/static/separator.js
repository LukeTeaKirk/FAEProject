(() => {
  const picker = $('#split-file');
  const run = $('#split-run');
  const status = $('#split-status');
  const tracks = $('#split-tracks');
  let voices = [];
  let urls = [];

  function clearResults() {
    tracks.querySelectorAll('audio').forEach(player => player.pause());
    tracks.replaceChildren();
    urls.forEach(url => URL.revokeObjectURL(url));
    urls = [];
    voices = [];
    $('#split-results').hidden = true;
  }

  picker.onchange = () => {
    clearResults();
    status.textContent = '';
    run.disabled = !picker.files.length;
  };

  async function prepare(file) {
    // Decode directly at the model's sample rate, then average all input channels.
    const context = new OfflineAudioContext(1, 1, 8000);
    const audio = await context.decodeAudioData(await file.arrayBuffer());
    if (!audio.length || audio.length > 15 * 8000) {
      throw new Error('Choose a clip between 0 and 15 seconds long.');
    }
    const mono = new Float32Array(audio.length);
    for (let channel = 0; channel < audio.numberOfChannels; channel++) {
      const samples = audio.getChannelData(channel);
      for (let i = 0; i < mono.length; i++) mono[i] += samples[i] / audio.numberOfChannels;
    }
    const pcm = new DataView(new ArrayBuffer(mono.length * 2));
    mono.forEach((x, i) => pcm.setInt16(i * 2, Math.round(Math.max(-1, Math.min(1, x)) * 32767), true));
    return pcm.buffer;
  }

  function preview(encoded, index) {
    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    const file = new File([bytes], 'Voice-' + (index + 1) + '.wav', {type: 'audio/wav'});
    const row = document.createElement('div');
    row.className = 'split-track';
    const label = document.createElement('strong');
    label.textContent = 'Voice ' + (index + 1);
    const player = document.createElement('audio');
    player.controls = true;
    player.setAttribute('aria-label', label.textContent);
    player.src = URL.createObjectURL(file);
    urls.push(player.src);
    player.onplay = () => tracks.querySelectorAll('audio').forEach(other => {
      if (other !== player) other.pause();
    });
    row.append(label, player);
    tracks.append(row);
    return file;
  }

  run.onclick = async () => {
    clearResults();
    picker.disabled = run.disabled = true;
    try {
      if (!['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) {
        throw new Error('Open Roundtable on localhost to process audio on this computer.');
      }
      status.textContent = 'Reading your recording…';
      const pcm = await prepare(picker.files[0]);
      status.textContent = 'Preparing the local model and separating four voices…';
      const response = await fetch('/api/separate', {
        method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body: pcm
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Separation failed.');
      if (result.tracks?.length !== 4) throw new Error('The separator returned incomplete audio.');
      voices = result.tracks.map(preview);
      $('#split-results').hidden = false;
      status.textContent = 'Four voices ready. Preview each track or open them together in the studio.';
    } catch (error) {
      clearResults();
      status.textContent = error.name === 'EncodingError' ? 'This browser could not decode that recording. Try a WAV file.' : error.message;
    } finally {
      picker.disabled = run.disabled = false;
    }
  };

  $('#split-send').onclick = () => {
    if (Call.active) {
      status.textContent = 'Leave your live call in the studio before loading these voices.';
      return;
    }
    tracks.querySelectorAll('audio').forEach(player => player.pause());
    Live.stop();
    people = defaults().map((person, i) => ({
      ...person, name: 'Voice ' + (i + 1), initials: 'V' + (i + 1), volume: 1
    }));
    files.clear();
    people.forEach((person, i) => files.set(person.id, voices[i]));
    selected = people[0].id;
    focusId = null;
    $('[data-mode="spatial"]').click();
    draw();
    $('[data-page="studio"]').click();
    $('#live-status').textContent = 'Four separated voices loaded. Press Play to hear them around the table.';
  };
  document.querySelectorAll('[data-page]').forEach(button => button.addEventListener('click', () => {
    if (button.dataset.page !== 'separation') tracks.querySelectorAll('audio').forEach(player => player.pause());
  }));
})();

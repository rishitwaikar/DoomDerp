/* Background scenery for the notes graph: star layers at different distances, a faint Milky Way band with nebula clouds far off, and an occasional shooting star or comet. All of it is small and dim on purpose, and sits outside the notes.
   addSky(scene, theme, starColor) is called once by notes.js; it animates itself and pauses while the tab is hidden. */
(function (root) {
  function addSky(scene, theme, starColor) {
    const T = root.THREE; if (!T || !scene) return null;
    const light = theme === "light", rnd = (a, b) => a + Math.random() * (b - a), dim = light ? 0.55 : 1;
    const onSphere = r => { const a = Math.random() * Math.PI * 2, b = Math.acos(2 * Math.random() - 1); return [r * Math.sin(b) * Math.cos(a), r * Math.sin(b) * Math.sin(a), r * Math.cos(b)]; };
    const sky = new T.Group(); sky.name = "sky"; scene.add(sky);

    // ---- stars at varied distances: a sparse near layer, and two far layers that drift at different rates
    const layers = [[260, 800, 1400, 1.3, 0.55], [1800, 4200, 6500, 3.6, 0.5], [1400, 7000, 10000, 5.5, 0.32]].map(([n, r0, r1, size, op]) => {
      const pos = new Float32Array(n * 3);
      for (let i = 0; i < n; i++) pos.set(onSphere(rnd(r0, r1)), i * 3);
      const g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(pos, 3));
      const p = new T.Points(g, new T.PointsMaterial({ color: starColor, size, sizeAttenuation: true, transparent: true, opacity: op * dim, depthWrite: false }));
      sky.add(p); return p; });

    const orbits = [];

    // ---- a Milky Way far off, drawn after photographs of it: a tilted band of blue-white and warm stars around the whole sky,
    //      a cream-gold glow at the core, dark dust lanes through the middle, small pink emission spots, and off the band one
    //      orange-gold nebula on a teal haze with a few bright stars that carry six-point spikes. No image files: all of it is drawn here.
    const gauss = () => (Math.random() + Math.random() + Math.random() + Math.random() - 2) / 2;       // roughly bell-shaped, -1..1
    const at = (a, lat, r) => [r * Math.cos(lat) * Math.cos(a), r * Math.sin(lat), r * Math.cos(lat) * Math.sin(a)];
    const milky = new T.Group(); milky.rotation.set(1.05, 0.4, 0.35); sky.add(milky);                   // tilted, so the band crosses the view diagonally
    const lane = a => 0.035 * Math.sin(a * 2.3 + 0.6) + 0.015 * Math.sin(a * 6.1);                      // the wavy midline the dust follows
    const band = (n, spread, size, op, coreBias) => { const pos = new Float32Array(n * 3), col = new Float32Array(n * 3);
      for (let i = 0; i < n; i++) { const a = coreBias && Math.random() < coreBias ? gauss() * 0.9 : Math.random() * Math.PI * 2, core = Math.exp(-a * a * 2), lat = gauss() * spread * (1 + 0.9 * core);
        pos.set(at(a, lat, rnd(11000, 14000)), i * 3);
        const u = Math.random(), warm = 0.18 + 0.45 * core, c = u < warm ? [1, 0.88, 0.68] : u < warm + 0.08 ? [1, 0.72, 0.78] : [0.8, 0.88, 1], d = rnd(0.55, 1);
        col.set(light ? [0.5 * d, 0.53 * d, 0.6 * d] : [c[0] * d, c[1] * d, c[2] * d], i * 3); }
      const g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(pos, 3)); g.setAttribute("color", new T.BufferAttribute(col, 3));
      milky.add(new T.Points(g, new T.PointsMaterial({ vertexColors: true, size, sizeAttenuation: true, transparent: true, opacity: op * dim, depthWrite: false }))); };
    band(6500, 0.17, 9, 0.34, 0.35); band(3200, 0.07, 13, 0.4, 0.6); band(500, 0.2, 22, 0.5, 0.3);
    const doc = root.document, c2d = () => { const cv = doc.createElement("canvas"); cv.width = cv.height = 128; return [cv, cv.getContext && cv.getContext("2d")]; };
    if (doc && doc.createElement) {
      const [cv, c2] = c2d();
      if (c2) {
        const gr = c2.createRadialGradient(64, 64, 0, 64, 64, 64);
        for (let i = 0; i <= 16; i++) { const x = i / 16; gr.addColorStop(x, `rgba(255,255,255,${(Math.exp(-x * x * 5.5) * (1 - x * x)).toFixed(4)})`); }      // bell-shaped: fades to nothing well before the edge, so no disc shows
        c2.fillStyle = gr; c2.fillRect(0, 0, 128, 128); const soft = new T.CanvasTexture(cv);
        const puff = (p, scale, color, op, order, blend) => { const sp = new T.Sprite(new T.SpriteMaterial({ map: soft, color, transparent: true, opacity: op * (light ? 0.5 : 1), depthWrite: false,
            blending: blend || (light ? T.NormalBlending : T.AdditiveBlending), rotation: rnd(0, 3.14) }));
          sp.position.set(p[0], p[1], p[2]); sp.scale.set(scale, scale * rnd(0.5, 0.85), 1); sp.renderOrder = order || 1; milky.add(sp); return sp; };
        const cloud = (a, lat, r, scale, color, op, n, order, blend) => { for (let i = 0; i < n; i++) puff(at(a + gauss() * scale / r * 0.9, lat + gauss() * scale / r * 0.5, r), scale * rnd(0.5, 1.15), color, op / Math.sqrt(n) * rnd(0.7, 1.2), order, blend); };
        // the band's own faint glow, all the way round, and the bright cream-gold core
        for (let i = 0; i < 46; i++) { const a = Math.random() * Math.PI * 2; puff(at(a, lane(a) + gauss() * 0.05, 12800), rnd(2600, 4200), 0xc9d6ff, rnd(0.016, 0.03)); }
        cloud(0, 0.01, 12800, 6000, 0xffe2b0, 0.15, 9); cloud(-0.12, 0.035, 12800, 2600, 0xfff1d8, 0.1, 5); cloud(0.3, -0.02, 12800, 3000, 0xffd49a, 0.07, 5);
        // dark dust lanes: small near-black puffs along the wavy midline, densest across the core (they only show against the glow)
        if (!light) for (let i = 0; i < 150; i++) { const a = gauss() * 1.5; puff(at(a, lane(a) + gauss() * 0.014, 12300), rnd(450, 1300), 0x04050a, rnd(0.16, 0.34) * Math.exp(-a * a * 0.5), 2, T.NormalBlending); }
        // small pink emission spots in the band
        for (let i = 0; i < 9; i++) { const a = gauss() * 1.3; puff(at(a, lane(a) + gauss() * 0.03, 12250), rnd(380, 800), 0xff6fa8, rnd(0.07, 0.12), 3); }
        // one nebula off the band: a teal haze and a red patch behind, orange-gold cloud in front, a white-hot heart
        const NA = 2.25, NL = 0.42, NR = 12000;
        cloud(NA + 0.05, NL + 0.02, NR + 400, 5200, 0x2fb7a8, 0.085, 5); cloud(NA - 0.2, NL + 0.06, NR + 400, 3400, 0xd9412b, 0.07, 4); cloud(NA + 0.22, NL - 0.1, NR + 400, 3000, 0x2b63c9, 0.06, 4);
        cloud(NA, NL, NR, 2100, 0xffa53a, 0.2, 14, 2); cloud(NA + 0.03, NL - 0.07, NR, 1500, 0xe8842a, 0.14, 8, 2); cloud(NA - 0.03, NL + 0.05, NR - 100, 900, 0xfff3d6, 0.2, 4, 3);
        if (!light) for (let i = 0; i < 14; i++) puff(at(NA + gauss() * 0.12, NL + gauss() * 0.1, NR - 200), rnd(300, 800), 0x1a0d05, rnd(0.12, 0.25), 3, T.NormalBlending);     // dark folds in the cloud
        // bright stars with six-point spikes: a few around the nebula, a scattering across the sky
        const [sv, s2] = c2d();
        if (s2 && s2.beginPath) { const g0 = s2.createRadialGradient(64, 64, 0, 64, 64, 14); g0.addColorStop(0, "rgba(255,255,255,1)"); g0.addColorStop(0.3, "rgba(255,255,255,.55)"); g0.addColorStop(1, "rgba(255,255,255,0)");
          s2.fillStyle = g0; s2.fillRect(0, 0, 128, 128);
          for (let k = 0; k < 3; k++) { const an = k * Math.PI / 3 + Math.PI / 6, len = k === 0 ? 62 : 50, x = Math.cos(an) * len, y = Math.sin(an) * len, lg = s2.createLinearGradient(64 - x, 64 - y, 64 + x, 64 + y);
            lg.addColorStop(0, "rgba(255,255,255,0)"); lg.addColorStop(0.5, "rgba(255,255,255,.85)"); lg.addColorStop(1, "rgba(255,255,255,0)");
            s2.strokeStyle = lg; s2.lineWidth = 1.4; s2.beginPath(); s2.moveTo(64 - x, 64 - y); s2.lineTo(64 + x, 64 + y); s2.stroke(); }
          const spikes = new T.CanvasTexture(sv);
          const star = (p, scale, color, op) => { const sp = new T.Sprite(new T.SpriteMaterial({ map: spikes, color, transparent: true, opacity: op * dim, depthWrite: false, blending: light ? T.NormalBlending : T.AdditiveBlending }));
            sp.position.set(p[0], p[1], p[2]); sp.scale.set(scale, scale, 1); sp.renderOrder = 4; milky.add(sp); };
          star(at(NA - 0.07, NL + 0.07, NR - 300), 1100, 0xffffff, 0.8);
          for (let i = 0; i < 12; i++) star(at(NA + gauss() * 0.4, NL + gauss() * 0.3, NR - 300), rnd(220, 520), Math.random() < 0.8 ? 0xbcd0ff : 0xffd9a0, rnd(0.45, 0.8));
          for (let i = 0; i < 34; i++) star(at(Math.random() * Math.PI * 2, gauss() * 0.9, rnd(9000, 11500)), rnd(160, 380), Math.random() < 0.7 ? 0xcfdcff : 0xffe0b0, rnd(0.35, 0.7)); }
      }
    }

    // ---- shooting stars and the odd slower comet: one short streak at a time, far behind the notes
    const streaks = [];
    function launch(comet) {
      const start = new T.Vector3(...onSphere(rnd(900, 1500))), dir = new T.Vector3(...onSphere(1)).cross(start).normalize();     // across the sky, not toward the notes
      const g = new T.BufferGeometry().setFromPoints([start.clone(), start.clone()]);
      const line = new T.Line(g, new T.LineBasicMaterial({ color: comet ? 0xbfe6ff : starColor, transparent: true, opacity: 0, depthWrite: false }));
      let head = null; if (comet) { head = new T.Mesh(new T.SphereGeometry(1.8, 10, 8), new T.MeshBasicMaterial({ color: 0xe8f6ff, transparent: true, opacity: 0 })); sky.add(head); }
      sky.add(line); streaks.push({ line, head, start, dir, t: 0, life: comet ? rnd(7, 10) : rnd(0.7, 1.2), speed: comet ? rnd(55, 80) : rnd(700, 1000), len: comet ? rnd(60, 90) : rnd(45, 80), peak: (comet ? 0.5 : 0.7) * dim });
    }
    let next = rnd(3, 7), last = null, raf = 0;
    function step(now) {
      raf = root.requestAnimationFrame ? root.requestAnimationFrame(step) : 0;
      const dt = last == null ? 0 : Math.min(0.1, (now - last) / 1000); last = now;
      if (root.document && root.document.hidden) return;
      const k = dt * 60;                                           // speeds above are per 60 Hz frame
      layers[1].rotation.y += 0.00004 * k; layers[2].rotation.y -= 0.00002 * k; layers[0].rotation.y += 0.00009 * k; milky.rotation.y += 0.000012 * k;
      for (const o of orbits) { o.pivot.rotation.y += o.speed * k; if (o.body) o.body.rotation.z += 0.004 * k; }
      next -= dt; if (next <= 0 && streaks.length < 2) { launch(Math.random() < 0.18); next = rnd(6, 14); }
      for (let i = streaks.length - 1; i >= 0; i--) { const s = streaks[i]; s.t += dt;
        const h = s.start.clone().addScaledVector(s.dir, s.speed * s.t), tail = h.clone().addScaledVector(s.dir, -s.len), op = Math.sin(Math.PI * Math.min(1, s.t / s.life)) * s.peak;
        s.line.geometry.setFromPoints([tail, h]); s.line.material.opacity = op; if (s.head) { s.head.position.copy(h); s.head.material.opacity = Math.min(1, op * 1.6); }
        if (s.t >= s.life) { sky.remove(s.line); s.line.geometry.dispose(); s.line.material.dispose(); if (s.head) { sky.remove(s.head); s.head.geometry.dispose(); s.head.material.dispose(); } streaks.splice(i, 1); } }
    }
    if (root.requestAnimationFrame) raf = root.requestAnimationFrame(step);
    return { group: sky, step, streaks, orbits, launch, stop: () => root.cancelAnimationFrame && root.cancelAnimationFrame(raf) };
  }
  root.addSky = addSky;
})(typeof window !== "undefined" ? window : globalThis);

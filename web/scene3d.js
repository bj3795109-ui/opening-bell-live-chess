import * as THREE from 'https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js';

const FILES = 'abcdefgh';
const REDUCED_MOTION = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

const _geoCache = {};
function getLathe(key, pts, segs = 24) {
  if (!_geoCache[key]) {
    _geoCache[key] = new THREE.LatheGeometry(pts.map(([x, y]) => new THREE.Vector2(x, y)), segs);
    _geoCache[key].computeVertexNormals();
  }
  return _geoCache[key];
}

function buildPieceMesh(ch) {
  const kind = ch.toLowerCase();
  const isWhite = ch === ch.toUpperCase();
  const mat = new THREE.MeshStandardMaterial({
    color: isWhite ? 0xf5f1e6 : 0x262b34,
    roughness: isWhite ? 0.28 : 0.22,
    metalness: isWhite ? 0.10 : 0.44,
    emissive: isWhite ? 0x10140f : 0x111722,
  });
  const trimMat = new THREE.MeshStandardMaterial({
    color: isWhite ? 0xd2d8c5 : 0xcfc2a3,
    roughness: 0.26,
    metalness: 0.55,
    emissive: isWhite ? 0x000000 : 0x1e1a12,
  });
  const g = new THREE.Group();
  if (!isWhite) {
    if (!_geoCache.b_rim) _geoCache.b_rim = new THREE.TorusGeometry(0.30, 0.015, 8, 28);
    const baseRim = new THREE.Mesh(_geoCache.b_rim, trimMat);
    baseRim.rotation.x = Math.PI / 2;
    baseRim.position.y = 0.055;
    g.add(baseRim);
  }

  const addLathe = (key, pts) => {
    const m = new THREE.Mesh(getLathe(key, pts), mat);
    m.castShadow = true;
    m.receiveShadow = true;
    g.add(m);
    return m;
  };

  if (kind === 'p') {
    addLathe('p', [
      [0, 0], [0.28, 0], [0.29, 0.06], [0.23, 0.11], [0.18, 0.15],
      [0.12, 0.38], [0.16, 0.42], [0.10, 0.46], [0.15, 0.56],
      [0.14, 0.67], [0.07, 0.74], [0, 0.76],
    ]);
  } else if (kind === 'r') {
    addLathe('r_body', [
      [0, 0], [0.32, 0], [0.33, 0.07], [0.25, 0.13], [0.21, 0.19],
      [0.18, 0.62], [0.25, 0.68], [0.25, 0.78], [0.17, 0.78], [0.17, 0.72], [0, 0.72],
    ]);
    if (!_geoCache.r_cren) _geoCache.r_cren = new THREE.BoxGeometry(0.11, 0.10, 0.11);
    for (let i = 0; i < 4; i++) {
      const a = (i * Math.PI) / 2 + Math.PI / 4;
      const c = new THREE.Mesh(_geoCache.r_cren, mat);
      c.position.set(Math.cos(a) * 0.19, 0.83, Math.sin(a) * 0.19);
      c.rotation.y = -a;
      c.castShadow = true;
      g.add(c);
    }
  } else if (kind === 'b') {
    addLathe('b_body', [
      [0, 0], [0.31, 0], [0.32, 0.07], [0.24, 0.13], [0.16, 0.22],
      [0.12, 0.52], [0.18, 0.56], [0.11, 0.61], [0.17, 0.74],
      [0.14, 0.88], [0.06, 0.96], [0, 0.98],
    ]);
    if (!_geoCache.b_orb) _geoCache.b_orb = new THREE.SphereGeometry(0.055, 14, 12);
    const orb = new THREE.Mesh(_geoCache.b_orb, trimMat);
    orb.position.y = 1.02;
    g.add(orb);
  } else if (kind === 'q') {
    addLathe('q_body', [
      [0, 0], [0.34, 0], [0.35, 0.08], [0.26, 0.14], [0.18, 0.24],
      [0.13, 0.64], [0.21, 0.69], [0.14, 0.74], [0.24, 0.96],
      [0.16, 1.02], [0.08, 1.08], [0, 1.09],
    ]);
    if (!_geoCache.q_orb) _geoCache.q_orb = new THREE.SphereGeometry(0.042, 12, 10);
    for (let i = 0; i < 6; i++) {
      const a = (i * Math.PI * 2) / 6;
      const p = new THREE.Mesh(_geoCache.q_orb, trimMat);
      p.position.set(Math.cos(a) * 0.19, 1.04, Math.sin(a) * 0.19);
      g.add(p);
    }
    const crown = new THREE.Mesh(_geoCache.q_orb, trimMat);
    crown.scale.setScalar(1.3);
    crown.position.y = 1.14;
    g.add(crown);
  } else if (kind === 'k') {
    addLathe('k_body', [
      [0, 0], [0.35, 0], [0.36, 0.08], [0.27, 0.15], [0.19, 0.25],
      [0.14, 0.68], [0.22, 0.73], [0.15, 0.78], [0.22, 1.02],
      [0.14, 1.08], [0.05, 1.10], [0, 1.11],
    ]);
    if (!_geoCache.k_v) _geoCache.k_v = new THREE.BoxGeometry(0.065, 0.22, 0.065);
    if (!_geoCache.k_h) _geoCache.k_h = new THREE.BoxGeometry(0.18, 0.06, 0.065);
    const v = new THREE.Mesh(_geoCache.k_v, trimMat);
    v.position.y = 1.22;
    const h = new THREE.Mesh(_geoCache.k_h, trimMat);
    h.position.y = 1.24;
    g.add(v, h);
  } else if (kind === 'n') {
    addLathe('n_base', [
      [0, 0], [0.32, 0], [0.33, 0.07], [0.25, 0.13], [0.19, 0.22], [0, 0.24],
    ]);
    if (!_geoCache.n_neck) _geoCache.n_neck = new THREE.BoxGeometry(0.24, 0.44, 0.28);
    if (!_geoCache.n_head) _geoCache.n_head = new THREE.BoxGeometry(0.22, 0.22, 0.38);
    if (!_geoCache.n_ear) _geoCache.n_ear = new THREE.ConeGeometry(0.06, 0.14, 4);
    const neck = new THREE.Mesh(_geoCache.n_neck, mat);
    neck.position.set(0, 0.44, -0.02);
    neck.rotation.x = -0.22;
    neck.castShadow = true;
    const head = new THREE.Mesh(_geoCache.n_head, mat);
    head.position.set(0, 0.69, 0.10);
    head.rotation.x = 0.28;
    head.castShadow = true;
    const earL = new THREE.Mesh(_geoCache.n_ear, trimMat);
    earL.position.set(-0.07, 0.84, -0.02);
    const earR = new THREE.Mesh(_geoCache.n_ear, trimMat);
    earR.position.set(0.07, 0.84, -0.02);
    g.add(neck, head, earL, earR);
    if (!isWhite) g.rotation.y = Math.PI;
  }
  return g;
}

export function initAmbientScene(canvas) {
  if (!canvas) return null;
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'high-performance' });
  } catch {
    return null;
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
  renderer.setSize(window.innerWidth, window.innerHeight, false);

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x07080b, 0.028);
  const camera = new THREE.PerspectiveCamera(54, window.innerWidth / window.innerHeight, 0.1, 120);
  camera.position.set(0, 2.5, 16);

  // Perspective grid horizon (Active Theory spatial floor)
  const grid = new THREE.GridHelper(90, 44, 0x9ee7ff, 0x162028);
  grid.position.y = -6.5;
  grid.material.opacity = 0.20;
  grid.material.transparent = true;
  scene.add(grid);

  // Volumetric-feel drifting particles
  const count = 420;
  const positions = new Float32Array(count * 3);
  const colors = new Float32Array(count * 3);
  const cLime = new THREE.Color(0xd6f27a);
  const cCyan = new THREE.Color(0x9ee7ff);
  const cOrange = new THREE.Color(0xff5c1c);

  for (let i = 0; i < count; i++) {
    positions[i * 3] = (Math.random() - 0.5) * 44;
    positions[i * 3 + 1] = (Math.random() - 0.5) * 24;
    positions[i * 3 + 2] = (Math.random() - 0.5) * 32 - 4;
    const pick = i % 7 === 0 ? cOrange : (i % 3 === 0 ? cCyan : cLime);
    colors[i * 3] = pick.r;
    colors[i * 3 + 1] = pick.g;
    colors[i * 3 + 2] = pick.b;
  }
  const pGeo = new THREE.BufferGeometry();
  pGeo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  pGeo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  const pMat = new THREE.PointsMaterial({
    size: 0.13,
    vertexColors: true,
    transparent: true,
    opacity: 0.72,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  const points = new THREE.Points(pGeo, pMat);
  scene.add(points);

  // Subtle orbital ring
  const ringGeo = new THREE.TorusGeometry(9.5, 0.02, 12, 96);
  const ringMat = new THREE.MeshBasicMaterial({ color: 0x9ee7ff, transparent: true, opacity: 0.18 });
  const ring = new THREE.Mesh(ringGeo, ringMat);
  ring.rotation.x = Math.PI * 0.42;
  ring.position.set(3, -1, -6);
  scene.add(ring);

  let targetX = 0, targetY = 0;
  const onMove = (e) => {
    targetX = (e.clientX / window.innerWidth - 0.5) * 2.2;
    targetY = -(e.clientY / window.innerHeight - 0.5) * 1.2;
  };
  window.addEventListener('pointermove', onMove, { passive: true });

  const onResize = () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight, false);
  };
  window.addEventListener('resize', onResize);

  let rafId = 0;
  const clock = new THREE.Clock();
  const tick = () => {
    rafId = requestAnimationFrame(tick);
    const t = clock.getElapsedTime();
    if (!REDUCED_MOTION()) {
      points.rotation.y = t * 0.024;
      points.rotation.x = Math.sin(t * 0.12) * 0.04;
      ring.rotation.z = t * 0.05;
      grid.position.z = (t * 0.65) % 2.04;
    }
    camera.position.x += (targetX - camera.position.x) * 0.035;
    camera.position.y += (2.5 + targetY - camera.position.y) * 0.035;
    camera.lookAt(0, 0, -4);
    renderer.render(scene, camera);
  };
  tick();
  return () => {
    cancelAnimationFrame(rafId);
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('resize', onResize);
    renderer.dispose();
  };
}

export function initHeroScene(container) {
  if (!container) return null;
  const canvas = document.createElement('canvas');
  canvas.className = 'hero-webgl';
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'high-performance' });
  } catch {
    return null;
  }
  container.prepend(canvas);
  const resize = () => {
    const w = container.clientWidth || 440;
    const h = container.clientHeight || 318;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  };

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(40, 1.35, 0.1, 40);
  camera.position.set(0, 2.35, 5.1);
  camera.lookAt(0, 0.6, 0);
  resize();

  scene.add(new THREE.HemisphereLight(0xeef6ff, 0x090b0f, 0.9));
  const key = new THREE.DirectionalLight(0xfffcf2, 2.0);
  key.position.set(4, 6, 4);
  scene.add(key);
  const rim = new THREE.PointLight(0xff5c1c, 4.2, 12);
  rim.position.set(-2.5, 2.4, -1.6);
  scene.add(rim);
  const emerald = new THREE.PointLight(0x9ee7ff, 2.8, 10);
  emerald.position.set(2.5, 1.2, 2.2);
  scene.add(emerald);

  const stage = new THREE.Group();
  stage.position.y = -0.35;
  scene.add(stage);

  // Miniature 4x4 spatial chess plinth
  const baseGeo = new THREE.BoxGeometry(2.65, 0.14, 2.65);
  const baseMat = new THREE.MeshStandardMaterial({ color: 0x0e1613, roughness: 0.35, metalness: 0.65 });
  const base = new THREE.Mesh(baseGeo, baseMat);
  base.position.y = -0.08;
  stage.add(base);

  const tileGeo = new THREE.BoxGeometry(0.58, 0.04, 0.58);
  const tileLight = new THREE.MeshStandardMaterial({ color: 0xe6dcc8, roughness: 0.36, metalness: 0.12 });
  const tileDark = new THREE.MeshStandardMaterial({ color: 0x4d6b59, roughness: 0.42, metalness: 0.24 });
  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 4; c++) {
      const tile = new THREE.Mesh(tileGeo, (r + c) % 2 === 0 ? tileLight : tileDark);
      tile.position.set((c - 1.5) * 0.60, 0.01, (r - 1.5) * 0.60);
      stage.add(tile);
    }
  }

  // Hero sculpted pieces
  const knight = buildPieceMesh('N');
  knight.scale.setScalar(1.38);
  knight.position.set(-0.32, 0.03, 0.28);
  knight.rotation.y = 0.45;
  stage.add(knight);

  const blackKing = buildPieceMesh('k');
  blackKing.scale.setScalar(1.18);
  blackKing.position.set(0.56, 0.03, -0.42);
  stage.add(blackKing);

  // Glowing orbital halo
  const halo = new THREE.Mesh(
    new THREE.TorusGeometry(1.85, 0.012, 12, 84),
    new THREE.MeshBasicMaterial({ color: 0xff5c1c, transparent: true, opacity: 0.52 }),
  );
  halo.rotation.x = Math.PI / 2 - 0.18;
  halo.position.y = 0.55;
  stage.add(halo);

  let drag = false, lastX = 0, spinVel = 0.004, targetRotY = -0.45, targetRotX = 0.14;
  container.addEventListener('pointerdown', (e) => { drag = true; lastX = e.clientX; });
  window.addEventListener('pointerup', () => { drag = false; });
  container.addEventListener('pointermove', (e) => {
    const rect = container.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / rect.width - 0.5;
    const ny = (e.clientY - rect.top) / rect.height - 0.5;
    if (drag) {
      const dx = e.clientX - lastX;
      lastX = e.clientX;
      targetRotY += dx * 0.012;
      spinVel = dx * 0.002;
    } else {
      targetRotX = 0.12 + ny * 0.22;
      targetRotY += nx * 0.01;
    }
  });
  window.addEventListener('resize', resize);

  let rafId = 0;
  const clock = new THREE.Clock();
  const tick = () => {
    rafId = requestAnimationFrame(tick);
    const t = clock.getElapsedTime();
    if (!REDUCED_MOTION() && !drag) {
      targetRotY += 0.0032 + spinVel * 0.2;
      spinVel *= 0.94;
      knight.position.y = 0.04 + Math.sin(t * 1.4) * 0.04;
      halo.rotation.z = t * 0.25;
    }
    stage.rotation.y += (targetRotY - stage.rotation.y) * 0.08;
    stage.rotation.x += (targetRotX - stage.rotation.x) * 0.08;
    renderer.render(scene, camera);
  };
  tick();
  return () => {
    cancelAnimationFrame(rafId);
    window.removeEventListener('resize', resize);
    renderer.dispose();
  };
}

export class RoomBoard3D {
  constructor(container, onSquareClick) {
    this.container = container;
    this.onSquareClick = onSquareClick;
    this.canvas = document.createElement('canvas');
    this.canvas.className = 'board-3d-canvas';
    this.container.append(this.canvas);

    this.renderer = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: true, alpha: true, powerPreference: 'high-performance' });
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(38, 1, 0.1, 60);

    this.scene.add(new THREE.HemisphereLight(0xf3f7ff, 0x1a221d, 1.15));
    const dir = new THREE.DirectionalLight(0xfffdf5, 1.85);
    dir.position.set(5, 11, 6);
    dir.castShadow = true;
    dir.shadow.mapSize.set(1024, 1024);
    this.scene.add(dir);
    const fill = new THREE.DirectionalLight(0xdce8ff, 1.05);
    fill.position.set(-5, 9, -6);
    this.scene.add(fill);
    const rim = new THREE.PointLight(0xc9e178, 2.2, 22);
    rim.position.set(-6, 4, -5);
    this.scene.add(rim);

    // Board plinth with rim for rank/file coordinate markings
    const frame = new THREE.Mesh(
      new THREE.BoxGeometry(9.2, 0.34, 9.2),
      new THREE.MeshStandardMaterial({ color: 0x0e1512, roughness: 0.35, metalness: 0.5 }),
    );
    frame.position.y = -0.18;
    frame.receiveShadow = true;
    this.scene.add(frame);

    const coordPlane = (label, rotZ = 0) => {
      const cv = document.createElement('canvas');
      cv.width = 64;
      cv.height = 64;
      const ctx = cv.getContext('2d');
      ctx.clearRect(0, 0, 64, 64);
      ctx.fillStyle = '#d8d2c5';
      ctx.font = '600 38px "IBM Plex Mono", ui-monospace, monospace';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(label, 32, 34);
      const tex = new THREE.CanvasTexture(cv);
      const mat = new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0.92, depthWrite: false });
      const plane = new THREE.Mesh(new THREE.PlaneGeometry(0.42, 0.42), mat);
      plane.rotation.x = -Math.PI / 2;
      plane.rotation.z = rotZ;
      return plane;
    };
    for (let i = 0; i < 8; i++) {
      const fWhite = coordPlane(FILES[i], 0);
      fWhite.position.set(i - 3.5, -0.004, 4.30);
      this.scene.add(fWhite);
      const fBlack = coordPlane(FILES[i], Math.PI);
      fBlack.position.set(i - 3.5, -0.004, -4.30);
      this.scene.add(fBlack);

      const rankStr = String(8 - i);
      const rWhite = coordPlane(rankStr, 0);
      rWhite.position.set(-4.30, -0.004, i - 3.5);
      this.scene.add(rWhite);
      const rBlack = coordPlane(rankStr, Math.PI);
      rBlack.position.set(4.30, -0.004, i - 3.5);
      this.scene.add(rBlack);
    }

    const sqGeo = new THREE.BoxGeometry(0.985, 0.08, 0.985);
    this.squareMeshes = {};
    this.hintMeshes = {};
    this.pieceNodes = [];
    this.piecesLayer = new THREE.Group();
    this.scene.add(this.piecesLayer);

    const hintDotGeo = new THREE.CylinderGeometry(0.15, 0.15, 0.03, 20);
    const hintRingGeo = new THREE.RingGeometry(0.32, 0.42, 28);
    hintRingGeo.rotateX(-Math.PI / 2);

    const focusGeo = new THREE.RingGeometry(0.38, 0.48, 4);
    focusGeo.rotateX(-Math.PI / 2);
    focusGeo.rotateY(Math.PI / 4);
    this.focusHalo = new THREE.Mesh(
      focusGeo,
      new THREE.MeshBasicMaterial({ color: 0x9ee7ff, transparent: true, opacity: 0.95, side: THREE.DoubleSide }),
    );
    this.focusHalo.scale.set(1.28, 1, 1.28);
    this.focusHalo.visible = false;
    this.scene.add(this.focusHalo);

    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        const sq = `${FILES[c]}${8 - r}`;
        const isDark = (r + c) % 2 === 1;
        const mat = new THREE.MeshStandardMaterial({
          color: isDark ? 0x52705e : 0xefe6d4,
          roughness: 0.45,
          metalness: 0.10,
        });
        const mesh = new THREE.Mesh(sqGeo, mat);
        mesh.position.set(c - 3.5, 0, r - 3.5);
        mesh.receiveShadow = true;
        mesh.userData = { sq, isDark, piece: '' };
        this.scene.add(mesh);
        this.squareMeshes[sq] = mesh;

        const dot = new THREE.Mesh(hintDotGeo, new THREE.MeshBasicMaterial({ color: 0xc9e178, transparent: true, opacity: 0.82 }));
        dot.position.set(c - 3.5, 0.06, r - 3.5);
        dot.visible = false;
        this.scene.add(dot);

        const ring = new THREE.Mesh(hintRingGeo, new THREE.MeshBasicMaterial({ color: 0xc9e178, transparent: true, opacity: 0.92 }));
        ring.position.set(c - 3.5, 0.06, r - 3.5);
        ring.visible = false;
        this.scene.add(ring);

        this.hintMeshes[sq] = { dot, ring };
      }
    }

    this.flipped = false;
    this.orbitYaw = 0;
    this.orbitPitch = 0.88;
    this.orbitDist = 11.4;
    this._lastMoveKey = '';
    this.raycaster = new THREE.Raycaster();
    this._downPos = null;
    this._dragging = false;
    this._moved = false;

    this._onDown = (e) => {
      this._downPos = { x: e.clientX, y: e.clientY };
      this._dragging = true;
      this._moved = false;
    };
    this._onMove = (e) => {
      if (!this._dragging || !this._downPos) return;
      const dx = e.clientX - this._downPos.x;
      const dy = e.clientY - this._downPos.y;
      if (Math.hypot(dx, dy) > 5) this._moved = true;
      if (this._moved) {
        this._downPos = { x: e.clientX, y: e.clientY };
        this.orbitYaw -= dx * 0.009;
        this.orbitPitch = Math.max(0.42, Math.min(1.42, this.orbitPitch + dy * 0.008));
      }
    };
    this._onUp = (e) => {
      if (this._dragging && !this._moved && this.onSquareClick) {
        const rect = this.canvas.getBoundingClientRect();
        const ndc = new THREE.Vector2(
          ((e.clientX - rect.left) / rect.width) * 2 - 1,
          -((e.clientY - rect.top) / rect.height) * 2 + 1,
        );
        this.raycaster.setFromCamera(ndc, this.camera);
        const hits = this.raycaster.intersectObjects(Object.values(this.squareMeshes), false);
        if (hits.length) {
          const ud = hits[0].object.userData;
          this.onSquareClick(ud.sq, ud.piece || '');
        }
      }
      this._dragging = false;
      this._downPos = null;
    };
    this._onWheel = (e) => {
      e.preventDefault();
      this.orbitDist = Math.max(8.0, Math.min(16.0, this.orbitDist + e.deltaY * 0.008));
    };

    this.canvas.addEventListener('pointerdown', this._onDown);
    window.addEventListener('pointermove', this._onMove);
    window.addEventListener('pointerup', this._onUp);
    this.canvas.addEventListener('wheel', this._onWheel, { passive: false });

    this._onResize = () => this.resize();
    window.addEventListener('resize', this._onResize);
    this.resize();

    this._raf = 0;
    const renderLoop = () => {
      this._raf = requestAnimationFrame(renderLoop);
      const baseYaw = this.flipped ? Math.PI : 0;
      const yaw = baseYaw + this.orbitYaw;
      const r = this.orbitDist * Math.cos(this.orbitPitch);
      this.camera.position.set(Math.sin(yaw) * r, this.orbitDist * Math.sin(this.orbitPitch), Math.cos(yaw) * r);
      this.camera.lookAt(0, 0.2, 0);
      for (const node of this.pieceNodes) {
        node.mesh.position.x += (node.tx - node.mesh.position.x) * 0.24;
        node.mesh.position.y += (0.04 - node.mesh.position.y) * 0.20;
        node.mesh.position.z += (node.tz - node.mesh.position.z) * 0.24;
      }
      this.renderer.render(this.scene, this.camera);
    };
    renderLoop();
  }

  resize() {
    const w = this.container.clientWidth || 360;
    const h = this.container.clientHeight || 360;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / Math.max(1, h);
    this.camera.updateProjectionMatrix();
  }

  resetCamera(flipped) {
    this.flipped = flipped;
    this.orbitYaw = 0;
    this.orbitPitch = 0.88;
  }

  setFocusSquare(sq) {
    if (!sq || !this.squareMeshes[sq]) {
      this.focusHalo.visible = false;
      return;
    }
    const p = this.squareMeshes[sq].position;
    this.focusHalo.position.set(p.x, 0.068, p.z);
    this.focusHalo.visible = true;
  }

  setState(fen, uci, opts = {}) {
    const { flipped = false, selected = null, legalTargets = [] } = opts;
    if (this.flipped !== flipped) {
      this.flipped = flipped;
      this.orbitYaw = 0;
    }
    const from = uci?.slice(0, 2);
    const to = uci?.slice(2, 4);
    const legal = new Set(legalTargets);

    const placement = (fen || '').split(' ')[0] || '8/8/8/8/8/8/8/8';
    const rows = placement.split('/');
    const boardPieces = {};
    rows.forEach((row, r) => {
      let c = 0;
      for (const ch of row) {
        if (/[1-8]/.test(ch)) c += Number(ch);
        else {
          if (c < 8) boardPieces[`${FILES[c]}${8 - r}`] = ch;
          c++;
        }
      }
    });

    for (const [sq, mesh] of Object.entries(this.squareMeshes)) {
      const piece = boardPieces[sq] || '';
      mesh.userData.piece = piece;
      const isSel = sq === selected;
      const isLast = sq === from || sq === to;
      if (isSel) {
        mesh.material.color.setHex(0xff5c1c);
        mesh.material.emissive.setHex(0x3b1204);
      } else if (isLast) {
        mesh.material.color.setHex(mesh.userData.isDark ? 0x9b8636 : 0xe7c56a);
        mesh.material.emissive.setHex(0x1e1808);
      } else {
        mesh.material.color.setHex(mesh.userData.isDark ? 0x52705e : 0xefe6d4);
        mesh.material.emissive.setHex(0x000000);
      }
      const hint = this.hintMeshes[sq];
      const canDrop = legal.has(sq);
      hint.dot.visible = canDrop && !piece;
      hint.ring.visible = canDrop && Boolean(piece);
    }

    // Rebuild / animate moved piece cleanly
    const moveKey = `${fen}|${uci || ''}`;
    const animateFrom = uci && moveKey !== this._lastMoveKey && uci.length >= 4 ? uci.slice(0, 2) : null;
    this._lastMoveKey = moveKey;
    while (this.piecesLayer.children.length) this.piecesLayer.remove(this.piecesLayer.children[0]);
    this.pieceNodes = [];
    for (const [sq, ch] of Object.entries(boardPieces)) {
      const col = FILES.indexOf(sq[0]);
      const row = 8 - Number(sq[1]);
      const tx = col - 3.5;
      const tz = row - 3.5;
      const mesh = buildPieceMesh(ch);
      if (animateFrom && sq === to) {
        const fc = FILES.indexOf(animateFrom[0]);
        const fr = 8 - Number(animateFrom[1]);
        if (fc >= 0 && fr >= 0) {
          mesh.position.set(fc - 3.5, 0.42, fr - 3.5);
        } else {
          mesh.position.set(tx, 0.04, tz);
        }
      } else {
        mesh.position.set(tx, 0.04, tz);
      }
      this.piecesLayer.add(mesh);
      this.pieceNodes.push({ sq, ch, mesh, tx, tz });
    }
  }

  dispose() {
    cancelAnimationFrame(this._raf);
    this.canvas.removeEventListener('pointerdown', this._onDown);
    window.removeEventListener('pointermove', this._onMove);
    window.removeEventListener('pointerup', this._onUp);
    this.canvas.removeEventListener('wheel', this._onWheel);
    window.removeEventListener('resize', this._onResize);
    this.renderer.dispose();
    this.canvas.remove();
  }
}

export function attachPointerTilt(el) {
  if (!el || REDUCED_MOTION()) return;
  el.addEventListener('pointermove', (e) => {
    const r = el.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width - 0.5;
    const y = (e.clientY - r.top) / r.height - 0.5;
    el.style.transform = `perspective(900px) rotateX(${(-y * 5).toFixed(2)}deg) rotateY(${(x * 6).toFixed(2)}deg) translateZ(4px)`;
  });
  el.addEventListener('pointerleave', () => {
    el.style.transform = '';
  });
}

window.OpeningBell3D = { initAmbientScene, initHeroScene, RoomBoard3D, attachPointerTilt };
window.dispatchEvent(new Event('openingbell-3d-ready'));

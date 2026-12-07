import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { Flame, Eye, Layers, RotateCw, RefreshCw } from 'lucide-react';

function getMotorThermalColor(temp) {
  const t = THREE.MathUtils.clamp((temp - 28) / 40, 0, 1);
  const c = new THREE.Color();
  if (t < 0.5) {
    c.lerpColors(new THREE.Color('#6fcf97'), new THREE.Color('#d9a75a'), t / 0.5);
  } else {
    c.lerpColors(new THREE.Color('#d9a75a'), new THREE.Color('#e5808a'), (t - 0.5) / 0.5);
  }
  return c;
}

export default function Motor3DView({
  assetId = 'MOTOR-01',
  temperature = null,
  vibration = null,
  current = null,
  voltage = null,
  humidity = null,
  motorState = 'UNKNOWN',
  status = 'UNKNOWN',
  compact = false,
}) {
  const mountRef = useRef(null);
  const [thermalMode, setThermalMode] = useState(true);
  const [cutaway, setCutaway] = useState(false);
  const [exploded, setExploded] = useState(false);
  const [autoRotate, setAutoRotate] = useState(true);
  const [hoveredPart, setHoveredPart] = useState(null);
  const [selectedPart, setSelectedPart] = useState(null);

  const propsRef = useRef({
    temperature,
    vibration,
    current,
    voltage,
    humidity,
    motorState,
    status,
    thermalMode,
    cutaway,
    exploded,
    autoRotate,
  });

  useEffect(() => {
    propsRef.current = {
      temperature,
      vibration,
      current,
      voltage,
      humidity,
      motorState,
      status,
      thermalMode,
      cutaway,
      exploded,
      autoRotate,
    };
  }, [temperature, vibration, current, voltage, humidity, motorState, status, thermalMode, cutaway, exploded, autoRotate]);

  const cameraResetRef = useRef(null);

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    const width = container.clientWidth || 640;
    const height = container.clientHeight || 420;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#0E0B12');
    scene.fog = new THREE.FogExp2('#0E0B12', 0.045);

    const camera = new THREE.PerspectiveCamera(40, width / height, 0.1, 100);
    camera.position.set(4.8, 3.0, 5.2);

    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;
    container.innerHTML = '';
    container.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.06;
    controls.minDistance = 2.8;
    controls.maxDistance = 11;
    controls.maxPolarAngle = Math.PI / 2 - 0.04;
    controls.target.set(0, 0.85, 0);

    cameraResetRef.current = () => {
      camera.position.set(4.8, 3.0, 5.2);
      controls.target.set(0, 0.85, 0);
      controls.update();
    };

    // Lighting
    const ambientLight = new THREE.AmbientLight('#c8b6dc', 0.6);
    scene.add(ambientLight);

    const keyLight = new THREE.DirectionalLight('#f4ebff', 2.0);
    keyLight.position.set(5, 8, 5);
    keyLight.castShadow = true;
    scene.add(keyLight);

    const rimLight = new THREE.PointLight('#6fcf97', 1.6, 14);
    rimLight.position.set(-4, 3.5, -3);
    scene.add(rimLight);

    const plumLight = new THREE.PointLight('#c8a6dc', 2.0, 14);
    plumLight.position.set(3.5, 2.5, -3.5);
    scene.add(plumLight);

    // Grid Floor
    const grid = new THREE.GridHelper(14, 24, '#3a2b4a', '#1b1424');
    grid.position.y = -0.01;
    scene.add(grid);

    const root = new THREE.Group();
    scene.add(root);

    const interactiveMeshes = [];
    const registerInteractive = (mesh, info) => {
      mesh.userData.partInfo = info;
      interactiveMeshes.push(mesh);
    };

    // Materials
    const baseMat = new THREE.MeshStandardMaterial({ color: '#1b1623', roughness: 0.7, metalness: 0.4 });
    const statorMat = new THREE.MeshStandardMaterial({
      color: '#2c2438',
      roughness: 0.38,
      metalness: 0.7,
      transparent: true,
      opacity: 1,
    });
    const finMat = new THREE.MeshStandardMaterial({
      color: '#3a304a',
      roughness: 0.35,
      metalness: 0.75,
      transparent: true,
      opacity: 1,
    });
    const shaftMat = new THREE.MeshStandardMaterial({ color: '#dcd6e6', roughness: 0.18, metalness: 0.92 });
    const rotorMat = new THREE.MeshStandardMaterial({ color: '#6b627d', roughness: 0.35, metalness: 0.85 });
    const copperCoilMat = new THREE.MeshStandardMaterial({
      color: '#d98c5f',
      roughness: 0.3,
      metalness: 0.82,
      emissive: new THREE.Color('#6fcf97'),
      emissiveIntensity: 0.2,
    });
    const espPcbMat = new THREE.MeshStandardMaterial({
      color: '#192924',
      roughness: 0.4,
      metalness: 0.3,
    });
    const ledMat = new THREE.MeshStandardMaterial({
      color: '#6fcf97',
      emissive: new THREE.Color('#6fcf97'),
      emissiveIntensity: 1.6,
    });

    // 1. Mounting Bedplate & Feet
    const bedplate = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.16, 1.9), baseMat);
    bedplate.position.y = 0.08;
    bedplate.receiveShadow = true;
    root.add(bedplate);

    [-0.75, 0.75].forEach((x) => {
      [-0.72, 0.72].forEach((z) => {
        const foot = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.24, 0.3), baseMat);
        foot.position.set(x, 0.24, z);
        root.add(foot);
      });
    });

    // 2. Internal Rotor & Copper Stator End-Windings
    const rotorGroup = new THREE.Group();
    rotorGroup.position.set(0, 0.96, 0);

    const rotorCore = new THREE.Mesh(new THREE.CylinderGeometry(0.46, 0.46, 1.45, 28), rotorMat);
    rotorCore.rotation.z = Math.PI / 2;
    registerInteractive(rotorCore, {
      name: 'Squirrel-Cage Rotor',
      detail: 'Laminated rotor core & aluminum conductor bars',
      metricKey: 'rotor',
    });
    rotorGroup.add(rotorCore);

    // Rotor bars
    for (let i = 0; i < 12; i++) {
      const ang = (i / 12) * Math.PI * 2;
      const bar = new THREE.Mesh(new THREE.BoxGeometry(1.48, 0.035, 0.035), shaftMat);
      bar.position.set(0, Math.cos(ang) * 0.46, Math.sin(ang) * 0.46);
      rotorGroup.add(bar);
    }

    // Drive Shaft extending out right (+X)
    const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 3.1, 24), shaftMat);
    shaft.rotation.z = Math.PI / 2;
    shaft.position.x = 0.35;
    registerInteractive(shaft, {
      name: 'Drive Shaft & Coupling',
      detail: 'Precision steel shaft · rotational RPM synced to load',
      metricKey: 'shaft',
    });
    rotorGroup.add(shaft);

    const couplingFlange = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.24, 0.14, 24), shaftMat);
    couplingFlange.rotation.z = Math.PI / 2;
    couplingFlange.position.x = 1.65;
    rotorGroup.add(couplingFlange);

    // Rear Cooling Impeller Fan (-X side)
    const fanGroup = new THREE.Group();
    fanGroup.position.x = -1.1;
    const fanHub = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.18, 0.14, 20), shaftMat);
    fanHub.rotation.z = Math.PI / 2;
    fanGroup.add(fanHub);
    for (let b = 0; b < 8; b++) {
      const blade = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.42, 0.03), new THREE.MeshStandardMaterial({ color: '#c8a6dc', metalness: 0.4, roughness: 0.4 }));
      const a = (b / 8) * Math.PI * 2;
      blade.position.set(0, Math.cos(a) * 0.34, Math.sin(a) * 0.34);
      blade.rotation.x = a;
      blade.rotation.y = 0.45;
      fanGroup.add(blade);
    }
    rotorGroup.add(fanGroup);
    root.add(rotorGroup);

    // Internal Stator Copper Coils (non-rotating)
    const statorWindingsGroup = new THREE.Group();
    statorWindingsGroup.position.set(0, 0.96, 0);
    [-0.78, 0.78].forEach((x) => {
      const endTurn = new THREE.Mesh(new THREE.TorusGeometry(0.55, 0.09, 14, 32), copperCoilMat);
      endTurn.rotation.y = Math.PI / 2;
      endTurn.position.x = x;
      registerInteractive(endTurn, {
        name: 'Stator Copper Windings',
        detail: '3-phase electromagnetic stator coils',
        metricKey: 'windings',
      });
      statorWindingsGroup.add(endTurn);
    });
    root.add(statorWindingsGroup);

    // 3. Ribbed Stator Outer Frame
    const housingGroup = new THREE.Group();
    housingGroup.position.set(0, 0.96, 0);

    const statorShell = new THREE.Mesh(new THREE.CylinderGeometry(0.76, 0.76, 1.68, 36), statorMat);
    statorShell.rotation.z = Math.PI / 2;
    statorShell.castShadow = true;
    registerInteractive(statorShell, {
      name: 'Stator Frame & Cooling Fins',
      detail: 'Ribbed aluminum-iron housing · DS18B20 body temp sensor',
      metricKey: 'stator',
    });
    housingGroup.add(statorShell);

    // 20 Radial Cooling Fins
    for (let f = 0; f < 20; f++) {
      const a = (f / 20) * Math.PI * 2;
      // Leave flat top space for terminal box
      if (Math.sin(a) > 0.85) continue;
      const fin = new THREE.Mesh(new THREE.BoxGeometry(1.56, 0.12, 0.03), finMat);
      fin.position.set(0, Math.sin(a) * 0.8, Math.cos(a) * 0.8);
      fin.rotation.x = -a;
      housingGroup.add(fin);
    }
    root.add(housingGroup);

    // 4. Drive-End Bell (+X) and Rear Fan Shroud (-X)
    const deBellGroup = new THREE.Group();
    deBellGroup.position.set(0.95, 0.96, 0);
    const deBell = new THREE.Mesh(new THREE.CylinderGeometry(0.52, 0.76, 0.28, 32), finMat);
    deBell.rotation.z = Math.PI / 2;
    registerInteractive(deBell, {
      name: 'Drive-End Bearing Housing',
      detail: 'Monitored by SW-420 vibration sensor (Pin D27)',
      metricKey: 'bearing',
    });
    deBellGroup.add(deBell);
    root.add(deBellGroup);

    const fanShroudGroup = new THREE.Group();
    fanShroudGroup.position.set(-1.08, 0.96, 0);
    const shroudBody = new THREE.Mesh(new THREE.CylinderGeometry(0.74, 0.72, 0.46, 32), finMat);
    shroudBody.rotation.z = Math.PI / 2;
    registerInteractive(shroudBody, {
      name: 'Cooling Fan Cowl',
      detail: 'Forced-air axial cooling intake shroud',
      metricKey: 'fan',
    });
    fanShroudGroup.add(shroudBody);
    root.add(fanShroudGroup);

    // 5. Top Terminal Box & ESP32-01 IoT Node Assembly
    const terminalGroup = new THREE.Group();
    terminalGroup.position.set(0.1, 1.88, 0);

    const termBox = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.34, 0.56), baseMat);
    termBox.castShadow = true;
    registerInteractive(termBox, {
      name: 'Terminal Box & INA219 Sensor',
      detail: 'Power termination + INA219 voltage/current monitor (D21, D22)',
      metricKey: 'terminal',
    });
    terminalGroup.add(termBox);

    // Mounted ESP32-01 board on top-side bracket
    const espBoard = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.05, 0.28), espPcbMat);
    espBoard.position.set(0, 0.2, 0);
    registerInteractive(espBoard, {
      name: 'ESP32-01 Telemetry Node',
      detail: 'Wi-Fi IoT gateway · DS18B20, DHT22, INA219, SW-420',
      metricKey: 'esp32',
    });
    terminalGroup.add(espBoard);

    const espChip = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.04, 0.16), shaftMat);
    espChip.position.set(-0.06, 0.24, 0);
    terminalGroup.add(espChip);

    const espLed = new THREE.Mesh(new THREE.SphereGeometry(0.035, 12, 12), ledMat);
    espLed.position.set(0.16, 0.24, 0.08);
    terminalGroup.add(espLed);

    root.add(terminalGroup);

    // Raycasting
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();

    const updateRay = (clientX, clientY) => {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(interactiveMeshes, false);
      return hits.length > 0 ? hits[0].object.userData.partInfo : null;
    };

    const handleMove = (e) => {
      const info = updateRay(e.clientX, e.clientY);
      setHoveredPart(info);
      renderer.domElement.style.cursor = info ? 'pointer' : 'grab';
    };
    const handleClick = (e) => {
      const info = updateRay(e.clientX, e.clientY);
      if (info) setSelectedPart(info);
    };

    renderer.domElement.addEventListener('pointermove', handleMove);
    renderer.domElement.addEventListener('click', handleClick);

    const handleResize = () => {
      if (!container) return;
      const w = container.clientWidth || 640;
      const h = container.clientHeight || 420;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener('resize', handleResize);

    let animId = 0;
    const clock = new THREE.Clock();

    const animate = () => {
      animId = requestAnimationFrame(animate);
      const dt = clock.getDelta();
      const elapsed = clock.elapsedTime;
      const state = propsRef.current;

      controls.autoRotate = state.autoRotate;
      controls.autoRotateSpeed = 0.85;
      controls.update();

      // Rotate rotor + fan if motor is running
      const isRunning = String(state.motorState).toUpperCase() === 'RUNNING';
      if (isRunning) {
        const rpmSpeed = THREE.MathUtils.clamp(4.5 + (state.current ?? 0) * 4, 4.5, 16);
        rotorGroup.rotation.x += dt * rpmSpeed;
      }

      // Thermal color mapping
      const thermCol = getMotorThermalColor(state.temperature);
      if (state.thermalMode) {
        statorMat.emissive.copy(thermCol);
        statorMat.emissiveIntensity = THREE.MathUtils.clamp((state.temperature - 26) / 48, 0.08, 0.45);
        copperCoilMat.emissive.copy(thermCol);
        copperCoilMat.emissiveIntensity = 0.45 + 0.2 * Math.sin(elapsed * 3);
      } else {
        statorMat.emissive.set('#1a1224');
        statorMat.emissiveIntensity = 0.1;
        copperCoilMat.emissive.set('#6fcf97');
        copperCoilMat.emissiveIntensity = 0.2;
      }

      // Cutaway transparency
      const targetOpacity = state.cutaway || state.exploded ? 0.22 : 1.0;
      statorMat.opacity = THREE.MathUtils.lerp(statorMat.opacity, targetOpacity, 0.1);
      finMat.opacity = THREE.MathUtils.lerp(finMat.opacity, targetOpacity, 0.1);
      statorMat.depthWrite = statorMat.opacity > 0.85;
      finMat.depthWrite = finMat.opacity > 0.85;

      // Exploded view offsets
      const exp = state.exploded ? 1 : 0;
      deBellGroup.position.x = THREE.MathUtils.lerp(deBellGroup.position.x, 0.95 + 0.65 * exp, 0.08);
      fanShroudGroup.position.x = THREE.MathUtils.lerp(fanShroudGroup.position.x, -1.08 - 0.72 * exp, 0.08);
      terminalGroup.position.y = THREE.MathUtils.lerp(terminalGroup.position.y, 1.88 + 0.55 * exp, 0.08);

      // LED status
      const isFault = state.status === 'Critical' || state.temperature > 58;
      ledMat.color.set(isFault ? '#e5808a' : '#6fcf97');
      ledMat.emissive.set(isFault ? '#e5808a' : '#6fcf97');
      ledMat.emissiveIntensity = 1.0 + 0.8 * Math.abs(Math.sin(elapsed * 3.5));

      // Vibration micro-shake
      const vibAmp = THREE.MathUtils.clamp((state.vibration ?? 0) * 0.004, 0, 0.018);
      root.position.y = Math.sin(elapsed * 42) * vibAmp * 0.5;
      root.position.z = Math.cos(elapsed * 39) * vibAmp;

      renderer.render(scene, camera);
    };

    animate();

    return () => {
      cancelAnimationFrame(animId);
      window.removeEventListener('resize', handleResize);
      renderer.domElement.removeEventListener('pointermove', handleMove);
      renderer.domElement.removeEventListener('click', handleClick);
      controls.dispose();
      renderer.dispose();
    };
  }, []);

  const activeInfo = hoveredPart || selectedPart;
  const isCritical = status === 'Critical' || (temperature != null && temperature > 58);

  return (
    <div className="gg-card overflow-hidden flex flex-col">
      {/* Top 3D Stage Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 border-b border-white/[0.07]">
        <div>
          <div className="flex items-center gap-2.5">
            <h3 className="text-[15px] font-medium text-white">
              {assetId} · 3D Motor Digital Twin
            </h3>
            <span
              className={`px-2.5 py-0.5 rounded-full text-[11px] font-medium ${
                isCritical ? 'gg-badge-critical' : 'gg-badge-normal'
              }`}
            >
              {status}
            </span>
          </div>
          <p className="text-[12px] text-[#8E8999] mt-0.5">
            Interactive Three.js induction motor + ESP32-01 hardware sensors · drag to orbit
          </p>
        </div>

        {/* Interactive Controls */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={() => setThermalMode(!thermalMode)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11.5px] font-medium transition-all cursor-pointer ${
              thermalMode ? 'gg-pill-active-soft' : 'gg-pill-outline'
            }`}
          >
            <Flame className="w-3.5 h-3.5" />
            Thermal
          </button>
          <button
            onClick={() => setCutaway(!cutaway)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11.5px] font-medium transition-all cursor-pointer ${
              cutaway ? 'gg-pill-active-soft' : 'gg-pill-outline'
            }`}
          >
            <Eye className="w-3.5 h-3.5" />
            X-Ray
          </button>
          <button
            onClick={() => setExploded(!exploded)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11.5px] font-medium transition-all cursor-pointer ${
              exploded ? 'gg-pill-active-soft' : 'gg-pill-outline'
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            Explode
          </button>
          <button
            onClick={() => setAutoRotate(!autoRotate)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11.5px] font-medium transition-all cursor-pointer ${
              autoRotate ? 'gg-pill-active-soft' : 'gg-pill-outline'
            }`}
          >
            <RotateCw className="w-3.5 h-3.5" />
            Spin
          </button>
          <button
            onClick={() => cameraResetRef.current?.()}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full text-[11.5px] gg-pill-outline cursor-pointer"
            title="Reset camera view"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Three.js Canvas + Floating HUD */}
      <div className={`relative w-full ${compact ? 'h-[340px]' : 'h-[430px]'} bg-[#0E0B12]`}>
        <div ref={mountRef} className="w-full h-full" />

        {/* Live Telemetry Overlay Pills */}
        <div className="absolute top-3.5 left-4 flex flex-wrap gap-2 pointer-events-none">
          <div className="px-3 py-1.5 rounded-xl bg-[#120F16]/85 backdrop-blur-md border border-white/10 text-[11.5px]">
            <span className="text-[#8E8999]">Body temp </span>
            <span className={`font-medium ${temperature > 55 ? 'text-[#E5808A]' : 'text-[#6FCF97]'}`}>
              {temperature == null ? '--' : `${temperature} °C`}
            </span>
          </div>
          <div className="px-3 py-1.5 rounded-xl bg-[#120F16]/85 backdrop-blur-md border border-white/10 text-[11.5px]">
            <span className="text-[#8E8999]">Supply </span>
            <span className="text-white font-medium">
              {voltage == null ? '--' : `${voltage} V`} · {current == null ? '--' : `${current} A`}
            </span>
          </div>
          <div className="px-3 py-1.5 rounded-xl bg-[#120F16]/85 backdrop-blur-md border border-white/10 text-[11.5px]">
            <span className="text-[#8E8999]">Rotor </span>
            <span className="text-[#6FCF97] font-medium">{motorState}</span>
          </div>
        </div>

        {/* Selected / Hovered Sub-component Inspector */}
        {activeInfo && (
          <div className="absolute bottom-3.5 left-4 right-4 sm:right-auto sm:max-w-sm px-4 py-3 rounded-xl bg-[#120F16]/90 backdrop-blur-md border border-[#C8A6DC]/30 pointer-events-none">
            <div className="flex items-center justify-between gap-3">
              <span className="text-[12.5px] font-medium text-white">{activeInfo.name}</span>
              <span className="text-[11px] text-[#C8A6DC]">Inspected</span>
            </div>
            <p className="text-[11.5px] text-[#8E8999] mt-0.5">{activeInfo.detail}</p>
          </div>
        )}
      </div>
    </div>
  );
}

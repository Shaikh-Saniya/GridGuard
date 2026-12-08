import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { Flame, Eye, Layers, RotateCw, RefreshCw } from 'lucide-react';

function getThermalColor(temp) {
  // Smoothly map 30°C -> cool lavender/mint, 50°C -> amber, 70°C+ -> coral red
  const t = THREE.MathUtils.clamp((temp - 30) / 45, 0, 1);
  const c = new THREE.Color();
  if (t < 0.45) {
    c.lerpColors(new THREE.Color('#6fcf97'), new THREE.Color('#d9a75a'), t / 0.45);
  } else {
    c.lerpColors(new THREE.Color('#d9a75a'), new THREE.Color('#e5808a'), (t - 0.45) / 0.55);
  }

  function getThermalColorFromStress(stress) {
    const c = new THREE.Color();
    if (stress == null) return new THREE.Color('#9C96A8');
    if (stress < 0.34) return c.set('#6fcf97');
    if (stress < 0.67) return c.set('#d9a75a');
    return c.set('#e5808a');
  }
  return c;
}

export default function Transformer3DView({
  assetId = 'TX-101',
  temperature = null,
  vibration = null,
  current = null,
  voltage = null,
  humidity = null,
  status = 'UNKNOWN',
  healthScore = null,
  thermalStressIndex = null,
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
    status,
    healthScore,
    thermalStressIndex,
    healthScore,
    thermalStressIndex,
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
      status,
      healthScore,
      thermalStressIndex,
      thermalMode,
      cutaway,
      exploded,
      autoRotate,
    };
  }, [temperature, vibration, current, voltage, humidity, status, healthScore, thermalStressIndex, thermalMode, cutaway, exploded, autoRotate]);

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
    camera.position.set(5.4, 3.6, 5.8);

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
    controls.minDistance = 3.2;
    controls.maxDistance = 12;
    controls.maxPolarAngle = Math.PI / 2 - 0.04;
    controls.target.set(0, 0.85, 0);

    cameraResetRef.current = () => {
      camera.position.set(5.4, 3.6, 5.8);
      controls.target.set(0, 0.85, 0);
      controls.update();
    };

    // Lighting matching GridGuard plum-dark aesthetic
    const ambientLight = new THREE.AmbientLight('#c8b6dc', 0.55);
    scene.add(ambientLight);

    const keyLight = new THREE.DirectionalLight('#f4ebff', 1.9);
    keyLight.position.set(6, 9, 6);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.width = 1024;
    keyLight.shadow.mapSize.height = 1024;
    scene.add(keyLight);

    const rimLight = new THREE.PointLight('#c8a6dc', 2.4, 15);
    rimLight.position.set(-4.5, 4.0, -3.5);
    scene.add(rimLight);

    const thermalPointLight = new THREE.PointLight('#e5808a', 0, 8);
    thermalPointLight.position.set(0, 1.2, 0);
    scene.add(thermalPointLight);

    // Subtle dark floor grid
    const grid = new THREE.GridHelper(14, 24, '#3a2b4a', '#1b1424');
    grid.position.y = -0.01;
    scene.add(grid);

    const floorMat = new THREE.MeshStandardMaterial({
      color: '#0b080f',
      roughness: 0.9,
      metalness: 0.1,
    });
    const floor = new THREE.Mesh(new THREE.CircleGeometry(7, 48), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.02;
    floor.receiveShadow = true;
    scene.add(floor);

    // Root Transformer Assembly (for vibration & rotation)
    const root = new THREE.Group();
    scene.add(root);

    const interactiveMeshes = [];
    const registerInteractive = (mesh, info) => {
      mesh.userData.partInfo = info;
      interactiveMeshes.push(mesh);
    };

    // Shared materials
    const plinthMat = new THREE.MeshStandardMaterial({ color: '#1b1623', roughness: 0.7, metalness: 0.35 });
    const tankMat = new THREE.MeshStandardMaterial({
      color: '#282133',
      roughness: 0.42,
      metalness: 0.65,
      transparent: true,
      opacity: 1,
    });
    const finMat = new THREE.MeshStandardMaterial({
      color: '#342b42',
      roughness: 0.35,
      metalness: 0.72,
    });
    const coreSteelMat = new THREE.MeshStandardMaterial({
      color: '#524963',
      roughness: 0.35,
      metalness: 0.85,
    });
    const copperWindingMat = new THREE.MeshStandardMaterial({
      color: '#d98c5f',
      roughness: 0.28,
      metalness: 0.82,
      emissive: new THREE.Color('#e5808a'),
      emissiveIntensity: 0.25,
    });
    const ceramicMat = new THREE.MeshStandardMaterial({
      color: '#8f7ba6',
      roughness: 0.25,
      metalness: 0.2,
    });
    const metalCapMat = new THREE.MeshStandardMaterial({
      color: '#d9d2e3',
      roughness: 0.2,
      metalness: 0.9,
    });

    // 1. Concrete / Steel Skid Base
    const baseGroup = new THREE.Group();
    const baseMesh = new THREE.Mesh(new THREE.BoxGeometry(3.1, 0.18, 2.2), plinthMat);
    baseMesh.position.y = 0.09;
    baseMesh.castShadow = true;
    baseMesh.receiveShadow = true;
    baseGroup.add(baseMesh);

    [-1.35, 1.35].forEach((x) => {
      [-0.9, 0.9].forEach((z) => {
        const bolt = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.22, 8), metalCapMat);
        bolt.position.set(x, 0.12, z);
        baseGroup.add(bolt);
      });
    });
    root.add(baseGroup);

    // 2. Internal Magnetic Core & 3-Phase Copper Windings
    const coreGroup = new THREE.Group();
    coreGroup.position.y = 0.25;

    // Bottom & top yokes
    const bottomYoke = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.22, 0.44), coreSteelMat);
    bottomYoke.position.y = 0.12;
    const topYoke = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.22, 0.44), coreSteelMat);
    topYoke.position.y = 1.24;
    coreGroup.add(bottomYoke, topYoke);

    // Three limbs + concentric copper coils
    [-0.58, 0, 0.58].forEach((x, idx) => {
      const limb = new THREE.Mesh(new THREE.BoxGeometry(0.24, 1.0, 0.36), coreSteelMat);
      limb.position.set(x, 0.68, 0);
      coreGroup.add(limb);

      const coil = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.24, 0.78, 24), copperWindingMat);
      coil.position.set(x, 0.68, 0);
      registerInteractive(coil, {
        name: `Phase ${['A', 'B', 'C'][idx]} Winding`,
        detail: 'Primary copper coil & silicon-steel core',
        metricKey: 'winding',
      });
      coreGroup.add(coil);
    });
    root.add(coreGroup);

    // 3. Main Oil Tank & Top Lid
    const tankGroup = new THREE.Group();
    const mainTank = new THREE.Mesh(new THREE.BoxGeometry(2.2, 1.55, 1.45), tankMat);
    mainTank.position.y = 0.96;
    mainTank.castShadow = true;
    mainTank.receiveShadow = true;
    registerInteractive(mainTank, {
      name: 'Main Oil Tank',
      detail: 'Mineral oil dielectric enclosure & thermal core',
      metricKey: 'oil',
    });
    tankGroup.add(mainTank);

    const lidGroup = new THREE.Group();
    const topPlate = new THREE.Mesh(new THREE.BoxGeometry(2.34, 0.1, 1.58), plinthMat);
    topPlate.position.y = 1.78;
    topPlate.castShadow = true;
    lidGroup.add(topPlate);
    tankGroup.add(lidGroup);
    root.add(tankGroup);

    // 4. Cooling Radiator Fin Banks (Left & Right)
    const leftRadiator = new THREE.Group();
    const rightRadiator = new THREE.Group();

    const buildRadiatorBank = (group, sideSign) => {
      const xOffset = sideSign * 1.28;
      // Manifold pipes
      const upperPipe = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.34, 12), finMat);
      upperPipe.rotation.z = Math.PI / 2;
      upperPipe.position.set(sideSign * 1.15, 1.48, 0);
      const lowerPipe = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.34, 12), finMat);
      lowerPipe.rotation.z = Math.PI / 2;
      lowerPipe.position.set(sideSign * 1.15, 0.48, 0);
      group.add(upperPipe, lowerPipe);

      for (let i = -3; i <= 3; i++) {
        const fin = new THREE.Mesh(new THREE.BoxGeometry(0.32, 1.18, 0.04), finMat);
        fin.position.set(xOffset, 0.98, i * 0.18);
        fin.castShadow = true;
        registerInteractive(fin, {
          name: sideSign < 0 ? 'Cooling Radiator Bank A' : 'Cooling Radiator Bank B',
          detail: 'Convection oil cooling fins & manifold',
          metricKey: 'radiator',
        });
        group.add(fin);
      }
    };

    buildRadiatorBank(leftRadiator, -1);
    buildRadiatorBank(rightRadiator, 1);
    root.add(leftRadiator, rightRadiator);

    // 5. Conservator Expansion Tank
    const conservatorGroup = new THREE.Group();
    const conservatorTank = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.24, 1.15, 24), tankMat);
    conservatorTank.rotation.z = Math.PI / 2;
    conservatorTank.position.set(-0.35, 2.28, -0.42);
    conservatorTank.castShadow = true;
    registerInteractive(conservatorTank, {
      name: 'Conservator Tank',
      detail: 'Oil thermal expansion reservoir & Buchholz feed',
      metricKey: 'conservator',
    });
    conservatorGroup.add(conservatorTank);

    [-0.7, 0.0].forEach((x) => {
      const bracket = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.46, 0.06), plinthMat);
      bracket.position.set(x, 2.02, -0.42);
      conservatorGroup.add(bracket);
    });
    root.add(conservatorGroup);

    // 6. High-Voltage Insulator Bushings (3 Phases)
    const bushingsGroup = new THREE.Group();
    const beaconMats = [];

    [-0.58, 0, 0.58].forEach((x, idx) => {
      const bushing = new THREE.Group();
      bushing.position.set(x, 1.82, 0.22);
      bushing.rotation.x = 0.08;

      const coreRod = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.08, 0.72, 16), ceramicMat);
      coreRod.position.y = 0.36;
      coreRod.castShadow = true;
      bushing.add(coreRod);

      for (let s = 0; s < 5; s++) {
        const shed = new THREE.Mesh(new THREE.CylinderGeometry(0.115, 0.13, 0.045, 20), ceramicMat);
        shed.position.y = 0.14 + s * 0.115;
        registerInteractive(shed, {
          name: `HV Bushing Phase ${['A', 'B', 'C'][idx]}`,
          detail: 'High-voltage porcelain insulator & terminal cap',
          metricKey: 'bushing',
        });
        bushing.add(shed);
      }

      const terminalCap = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.12, 16), metalCapMat);
      terminalCap.position.y = 0.76;
      bushing.add(terminalCap);

      const beaconMat = new THREE.MeshStandardMaterial({
        color: '#e5808a',
        emissive: new THREE.Color('#e5808a'),
        emissiveIntensity: 1.6,
        roughness: 0.2,
      });
      beaconMats.push(beaconMat);
      const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.055, 16, 16), beaconMat);
      beacon.position.y = 0.86;
      bushing.add(beacon);

      bushingsGroup.add(bushing);
    });
    root.add(bushingsGroup);

    // 7. Animated Current Flow Particles around Windings
    const particleCount = 42;
    const particlePositions = new Float32Array(particleCount * 3);
    const particleGeo = new THREE.BufferGeometry();
    particleGeo.setAttribute('position', new THREE.BufferAttribute(particlePositions, 3));
    const particleMat = new THREE.PointsMaterial({
      color: '#c8a6dc',
      size: 0.06,
      transparent: true,
      opacity: 0.85,
    });
    const particles = new THREE.Points(particleGeo, particleMat);
    root.add(particles);

    // Raycaster for hover/click part inspection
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

    // Animation loop
    let animId = 0;
    const clock = new THREE.Clock();

    const animate = () => {
      animId = requestAnimationFrame(animate);
      const elapsed = clock.getElapsedTime();
      const state = propsRef.current;

      // Auto-rotate
      controls.autoRotate = state.autoRotate;
      controls.autoRotateSpeed = 0.85;
      controls.update();

      // Thermal color mapping
      const thermCol = state.thermalStressIndex != null
        ? getThermalColorFromStress(Number(state.thermalStressIndex))
        : getThermalColor(state.temperature);
      if (state.thermalMode) {
        tankMat.emissive.copy(thermCol);
        tankMat.emissiveIntensity = THREE.MathUtils.clamp((state.temperature - 35) / 55, 0.06, 0.42);
        copperWindingMat.emissive.copy(thermCol);
        copperWindingMat.emissiveIntensity = 0.5 + 0.25 * Math.sin(elapsed * 3.2);
        thermalPointLight.color.copy(thermCol);
        thermalPointLight.intensity = THREE.MathUtils.clamp((state.temperature - 35) / 30, 0.2, 2.2);
      } else {
        tankMat.emissive.set('#1a1224');
        tankMat.emissiveIntensity = 0.1;
        copperWindingMat.emissive.set('#c8a6dc');
        copperWindingMat.emissiveIntensity = 0.15;
        thermalPointLight.intensity = 0.35;
      }

      // Cutaway / X-Ray mode
      const targetOpacity = state.cutaway || state.exploded ? 0.24 : 1.0;
      tankMat.opacity = THREE.MathUtils.lerp(tankMat.opacity, targetOpacity, 0.1);
      tankMat.depthWrite = tankMat.opacity > 0.85;

      // Exploded offsets
      const exp = state.exploded ? 1 : 0;
      leftRadiator.position.x = THREE.MathUtils.lerp(leftRadiator.position.x, -0.55 * exp, 0.08);
      rightRadiator.position.x = THREE.MathUtils.lerp(rightRadiator.position.x, 0.55 * exp, 0.08);
      lidGroup.position.y = THREE.MathUtils.lerp(lidGroup.position.y, 0.55 * exp, 0.08);
      bushingsGroup.position.y = THREE.MathUtils.lerp(bushingsGroup.position.y, 0.72 * exp, 0.08);
      conservatorGroup.position.y = THREE.MathUtils.lerp(conservatorGroup.position.y, 0.72 * exp, 0.08);

      // Phase beacons
      const isCrit =
        String(state.status || '').toUpperCase() === 'CRITICAL'
        || Number(state.healthScore) < 60
        || Number(state.thermalStressIndex) >= 0.67;
      beaconMats.forEach((bm, idx) => {
        if (isCrit && idx !== 1) {
          bm.color.set('#e5808a');
          bm.emissive.set('#e5808a');
          bm.emissiveIntensity = 1.2 + 1.1 * Math.abs(Math.sin(elapsed * 4.5 + idx));
        } else {
          bm.color.set('#6fcf97');
          bm.emissive.set('#6fcf97');
          bm.emissiveIntensity = 1.1;
        }
      });

      // Vibration micro-oscillation
      const vibAmp = THREE.MathUtils.clamp((state.vibration ?? 0) * 0.0045, 0, 0.022);
      root.position.x = Math.sin(elapsed * 38) * vibAmp;
      root.position.z = Math.cos(elapsed * 44) * vibAmp * 0.8;

      // Current particles orbiting the 3 coils
      const speedScale = state.current == null
        ? 0
        : THREE.MathUtils.clamp(state.current / 120, 0.5, 2.5);
      const posArr = particleGeo.attributes.position.array;
      for (let i = 0; i < particleCount; i++) {
        const coilIdx = i % 3;
        const cx = [-0.58, 0, 0.58][coilIdx];
        const angle = elapsed * 2.2 * speedScale + (i / particleCount) * Math.PI * 6;
        const yOff = 0.58 + (((elapsed * 0.5 + i * 0.08) % 1) - 0.5) * 0.7;
        posArr[i * 3] = cx + Math.cos(angle) * 0.3;
        posArr[i * 3 + 1] = yOff + 0.35;
        posArr[i * 3 + 2] = Math.sin(angle) * 0.3;
      }
      particleGeo.attributes.position.needsUpdate = true;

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
  const normalizedStatus = String(status || '').toUpperCase();
  const isCritical =
    normalizedStatus === 'CRITICAL'
    || (healthScore != null && Number(healthScore) < 60)
    || (thermalStressIndex != null && Number(thermalStressIndex) >= 0.67);

  return (
    <div className="gg-card overflow-hidden flex flex-col">
      {/* Top 3D Stage Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 border-b border-white/[0.07]">
        <div>
          <div className="flex items-center gap-2.5">
            <h3 className="text-[15px] font-medium text-white">
              {assetId} · 3D Digital Twin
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
            Interactive Three.js substation transformer · drag to orbit, scroll to zoom, click parts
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
            <span className="text-[#8E8999]">Oil temp </span>
            <span className={`font-medium ${temperature > 60 ? 'text-[#E5808A]' : 'text-[#6FCF97]'}`}>
              {temperature == null ? '--' : `${temperature} °C`}
            </span>
          </div>
          <div className="px-3 py-1.5 rounded-xl bg-[#120F16]/85 backdrop-blur-md border border-white/10 text-[11.5px]">
            <span className="text-[#8E8999]">Vibration </span>
            <span className="text-white font-medium">{vibration == null ? '--' : `${vibration} mm/s`}</span>
          </div>
          <div className="px-3 py-1.5 rounded-xl bg-[#120F16]/85 backdrop-blur-md border border-white/10 text-[11.5px]">
            <span className="text-[#8E8999]">Load </span>
            <span className="text-[#C8A6DC] font-medium">
              {current == null ? '--' : `${current} A`} · {voltage == null ? '--' : `${voltage} V`}
            </span>
          </div>
          <div className="px-3 py-1.5 rounded-xl bg-[#120F16]/85 backdrop-blur-md border border-white/10 text-[11.5px]">
            <span className="text-[#8E8999]">Health </span>
            <span className="text-white font-medium">{healthScore == null ? '--' : `${healthScore}%`}</span>
          </div>
          <div className="px-3 py-1.5 rounded-xl bg-[#120F16]/85 backdrop-blur-md border border-white/10 text-[11.5px]">
            <span className="text-[#8E8999]">Thermal stress </span>
            <span className="font-medium" style={{ color: thermalStressIndex >= 0.67 ? '#E5808A' : thermalStressIndex >= 0.34 ? '#D9A75A' : '#6FCF97' }}>
              {thermalStressIndex == null ? '--' : Number(thermalStressIndex).toFixed(2)}
            </span>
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

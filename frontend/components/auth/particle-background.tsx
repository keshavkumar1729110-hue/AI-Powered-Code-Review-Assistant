"use client";

import React, { useEffect, useRef } from "react";

interface ParticleBackgroundProps {
  className?: string;
}

const TAU = Math.PI * 2;

/**
 * Renders an optimized 3D flowing white particle wave field on pure #050505 black.
 * Uses preallocated typed arrays and offscreen soft-glow sprites for silky 60fps
 * rendering with zero external dependencies and full reduced-motion fallback.
 */
export function ParticleBackground({ className = "" }: ParticleBackgroundProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) return;

    const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let prefersReducedMotion = reducedMotionQuery.matches;

    let width = 0;
    let height = 0;
    let dpr = 1;
    let rafId: number | null = null;
    let isPageVisible = !document.hidden;

    // Smoothed pointer state in normalized [-1, 1] space
    const pointer = { x: 0, y: 0, targetX: 0, targetY: 0, active: false };

    // Pre-rendered radial glow sprites (white core & subtle violet tint)
    const createGlowSprite = (r: number, g: number, b: number) => {
      const sprite = document.createElement("canvas");
      sprite.width = 24;
      sprite.height = 24;
      const sctx = sprite.getContext("2d");
      if (!sctx) return null;
      const grad = sctx.createRadialGradient(12, 12, 0.5, 12, 12, 12);
      grad.addColorStop(0, `rgba(${r}, ${g}, ${b}, 1)`);
      grad.addColorStop(0.28, `rgba(${r}, ${g}, ${b}, 0.72)`);
      grad.addColorStop(0.6, `rgba(${r}, ${g}, ${b}, 0.14)`);
      grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);
      sctx.fillStyle = grad;
      sctx.fillRect(0, 0, 24, 24);
      return sprite;
    };

    const whiteSprite = createGlowSprite(255, 255, 255);
    const violetSprite = createGlowSprite(167, 139, 250);

    // Parametric 3D wave ribbon geometry stored in typed arrays for zero GC churn
    let cols = 72;
    let rows = 38;
    let waveCount = cols * rows;
    let gridU = new Float32Array(0);
    let gridV = new Float32Array(0);
    let gridJitter = new Float32Array(0);
    let gridAccent = new Float32Array(0);

    // Secondary floating ambient dust particles for volumetric depth
    let dustCount = 260;
    let dustX = new Float32Array(0);
    let dustY = new Float32Array(0);
    let dustZ = new Float32Array(0);
    let dustPhase = new Float32Array(0);
    let dustSize = new Float32Array(0);

    // Deterministic lightweight PRNG so static/reduced-motion frame looks identical and balanced
    const makeRng = (seed: number) => {
      let s = seed >>> 0;
      return () => {
        s = (s * 1664525 + 1013904223) >>> 0;
        return s / 4294967296;
      };
    };

    const initGeometry = () => {
      const compact = width < 768;
      cols = compact ? 44 : width < 1280 ? 64 : 80;
      rows = compact ? 26 : width < 1280 ? 34 : 40;
      waveCount = cols * rows;
      dustCount = compact ? 110 : 280;

      const rand = makeRng(4207);
      gridU = new Float32Array(waveCount);
      gridV = new Float32Array(waveCount);
      gridJitter = new Float32Array(waveCount);
      gridAccent = new Float32Array(waveCount);

      let idx = 0;
      for (let r = 0; r < rows; r++) {
        const vNorm = r / (rows - 1) - 0.5;
        for (let c = 0; c < cols; c++) {
          const uNorm = c / (cols - 1) - 0.5;
          // Slight organic jitter breaks rigid grid banding
          gridU[idx] = uNorm + (rand() - 0.5) * 0.011;
          gridV[idx] = vNorm + (rand() - 0.5) * 0.016;
          gridJitter[idx] = rand() * TAU;
          // Subtle violet sparkle reserved for a small fraction of crest particles
          gridAccent[idx] = rand() > 0.87 ? 1 : 0;
          idx++;
        }
      }

      dustX = new Float32Array(dustCount);
      dustY = new Float32Array(dustCount);
      dustZ = new Float32Array(dustCount);
      dustPhase = new Float32Array(dustCount);
      dustSize = new Float32Array(dustCount);
      for (let i = 0; i < dustCount; i++) {
        dustX[i] = (rand() - 0.5) * 1800;
        dustY[i] = (rand() - 0.5) * 1100;
        dustZ[i] = rand() * 1400 - 300;
        dustPhase[i] = rand() * TAU;
        dustSize[i] = 0.7 + rand() * 1.45;
      }
    };

    const resize = () => {
      const parent = canvas.parentElement;
      width = parent ? parent.clientWidth : window.innerWidth;
      height = parent ? parent.clientHeight : window.innerHeight;
      dpr = Math.min(window.devicePixelRatio || 1, 2);

      canvas.width = Math.max(1, Math.floor(width * dpr));
      canvas.height = Math.max(1, Math.floor(height * dpr));
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      initGeometry();
      if (prefersReducedMotion) {
        renderFrame(18.5);
      }
    };

    const renderFrame = (t: number) => {
      // Smooth camera inertia
      pointer.x += (pointer.targetX - pointer.x) * 0.045;
      pointer.y += (pointer.targetY - pointer.y) * 0.045;

      // Pure near-black base
      ctx.fillStyle = "#050505";
      ctx.fillRect(0, 0, width, height);

      // Subtle atmospheric violet halo behind the primary wave crest
      const haloX = width * (0.28 + pointer.x * 0.04);
      const haloY = height * (0.52 + pointer.y * 0.03);
      const haloRadius = Math.max(width, height) * 0.62;
      const halo = ctx.createRadialGradient(haloX, haloY, 0, haloX, haloY, haloRadius);
      halo.addColorStop(0, "rgba(139, 92, 246, 0.09)");
      halo.addColorStop(0.38, "rgba(99, 102, 241, 0.032)");
      halo.addColorStop(1, "rgba(5, 5, 5, 0)");
      ctx.fillStyle = halo;
      ctx.fillRect(0, 0, width, height);

      const cx = width * 0.5;
      const cy = height * 0.53;
      const fov = Math.min(width, height) * 0.92;
      const spanX = Math.max(width * 1.48, 1280);
      const spanZ = 980;
      const cameraZ = 660;

      // Slow organic camera tilt modulated gently by mouse position
      const rotX = 0.48 + Math.sin(t * 0.14) * 0.06 + pointer.y * 0.11;
      const rotY = -0.16 + Math.cos(t * 0.11) * 0.08 + pointer.x * 0.16;
      const cosX = Math.cos(rotX);
      const sinX = Math.sin(rotX);
      const cosY = Math.cos(rotY);
      const sinY = Math.sin(rotY);

      // Render distant floating ambient depth dust first
      ctx.globalCompositeOperation = "lighter";
      for (let i = 0; i < dustCount; i++) {
        const driftX = dustX[i] + Math.sin(t * 0.18 + dustPhase[i]) * 26;
        const driftY = dustY[i] + Math.cos(t * 0.14 + dustPhase[i] * 1.3) * 20;
        const z = dustZ[i] + cameraZ;
        if (z < 60) continue;

        const scale = fov / z;
        const sx = cx + (driftX + pointer.x * 38) * scale;
        const sy = cy + (driftY + pointer.y * 28) * scale;
        if (sx < -20 || sx > width + 20 || sy < -20 || sy > height + 20) continue;

        const twinkle = 0.55 + 0.45 * Math.sin(t * 0.8 + dustPhase[i] * 2.1);
        const alpha = Math.min(0.42, (1 - dustZ[i] / 1450) * 0.36 * twinkle);
        if (alpha <= 0.02) continue;

        const sz = dustSize[i] * Math.min(1.5, scale * 1.2);
        ctx.fillStyle = `rgba(255, 255, 255, ${alpha.toFixed(3)})`;
        ctx.fillRect(sx, sy, sz, sz);
      }

      // Render flowing 3D organic wave field
      const timeSlow = t * 0.42;
      const timeFlow = t * 0.27;
      const mouseWorldX = pointer.x * spanX * 0.42;
      const mouseWorldZ = pointer.y * spanZ * 0.42;

      for (let i = 0; i < waveCount; i++) {
        const u = gridU[i];
        const v = gridV[i];
        const j = gridJitter[i];

        // Flowing lateral displacement creates organic ribbon folds
        const x0 = u * spanX + Math.sin(v * 5.2 + timeFlow) * 44;
        const z0 = v * spanZ + Math.cos(u * 4.6 - timeFlow * 0.85) * 38;

        // Multi-harmonic wave height creating silky sweeping ridges
        const wave1 = Math.sin(u * 6.4 + timeSlow) * Math.cos(v * 4.8 - timeSlow * 0.65) * 112;
        const wave2 = Math.sin((u * 1.15 + v * 0.95) * 9.5 - timeSlow * 1.15) * 52;
        const wave3 = Math.cos((u * 0.7 - v * 1.45) * 12.0 + timeFlow * 1.4 + j * 0.15) * 26;
        // Gentle vertical arc gives a futuristic horizon/shell silhouette
        const dome = -Math.pow(u * 1.35, 2) * 85 - Math.pow(v * 1.3, 2) * 40;

        let ripple = 0;
        if (pointer.active) {
          const dx = x0 - mouseWorldX;
          const dz = z0 - mouseWorldZ;
          const distSq = dx * dx + dz * dz;
          if (distSq < 130000) {
            const dist = Math.sqrt(distSq);
            ripple = Math.cos(dist * 0.022 - t * 2.4) * (1 - dist / 360) * 36;
          }
        }

        const y0 = wave1 + wave2 + wave3 + dome + ripple + 75;

        // Rotate around Y then X
        const rx = x0 * cosY - z0 * sinY;
        const rz1 = x0 * sinY + z0 * cosY;
        const ry = y0 * cosX - rz1 * sinX;
        const rz = y0 * sinX + rz1 * cosX + cameraZ;

        if (rz < 90) continue;

        const scale = fov / rz;
        const sx = cx + rx * scale;
        const sy = cy + ry * scale;
        if (sx < -30 || sx > width + 30 || sy < -30 || sy > height + 30) continue;

        // Edge & depth fade so the wave dissolves smoothly into pure black
        const edgeFade =
          Math.max(0, 1 - Math.pow(Math.abs(u) * 2.02, 2.2)) *
          Math.max(0, 1 - Math.pow(Math.abs(v) * 2.06, 2.0));
        const depthNorm = Math.max(0, Math.min(1, 1 - (rz - 220) / 1180));
        const crestHighlight = Math.max(0, Math.min(1, (130 - y0) / 260));
        const alpha = edgeFade * (0.14 + depthNorm * 0.56 + crestHighlight * 0.34);
        if (alpha <= 0.035) continue;

        const radius = Math.max(0.75, Math.min(3.4, (0.95 + crestHighlight * 0.9) * scale * 1.45));
        const isViolet = gridAccent[i] === 1 && crestHighlight > 0.36;

        if (radius > 1.85 && whiteSprite && violetSprite) {
          ctx.globalAlpha = Math.min(0.92, alpha * 0.95);
          const drawSize = radius * 3.6;
          ctx.drawImage(
            isViolet ? violetSprite : whiteSprite,
            sx - drawSize * 0.5,
            sy - drawSize * 0.5,
            drawSize,
            drawSize
          );
        } else {
          ctx.globalAlpha = 1;
          ctx.fillStyle = isViolet
            ? `rgba(167, 139, 250, ${Math.min(0.88, alpha).toFixed(3)})`
            : `rgba(255, 255, 255, ${Math.min(0.9, alpha).toFixed(3)})`;
          ctx.fillRect(sx - radius * 0.5, sy - radius * 0.5, radius, radius);
        }
      }

      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";
    };

    const startTime = performance.now();
    const tick = (now: number) => {
      if (prefersReducedMotion || !isPageVisible) {
        rafId = null;
        return;
      }
      const elapsed = (now - startTime) * 0.001 + 12.0;
      renderFrame(elapsed);
      rafId = window.requestAnimationFrame(tick);
    };

    const startLoop = () => {
      if (rafId !== null || prefersReducedMotion || !isPageVisible) return;
      rafId = window.requestAnimationFrame(tick);
    };

    const stopLoop = () => {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
    };

    const handlePointerMove = (e: PointerEvent) => {
      if (prefersReducedMotion) return;
      pointer.targetX = (e.clientX / Math.max(1, width)) * 2 - 1;
      pointer.targetY = (e.clientY / Math.max(1, height)) * 2 - 1;
      pointer.active = true;
    };

    const handlePointerLeave = () => {
      pointer.targetX = 0;
      pointer.targetY = 0;
      pointer.active = false;
    };

    const handleVisibility = () => {
      isPageVisible = !document.hidden;
      if (isPageVisible) {
        startLoop();
      } else {
        stopLoop();
      }
    };

    const handleMotionPref = (e: MediaQueryListEvent) => {
      prefersReducedMotion = e.matches;
      if (prefersReducedMotion) {
        stopLoop();
        renderFrame(18.5);
      } else {
        startLoop();
      }
    };

    resize();
    if (prefersReducedMotion) {
      renderFrame(18.5);
    } else {
      startLoop();
    }

    window.addEventListener("resize", resize, { passive: true });
    window.addEventListener("pointermove", handlePointerMove, { passive: true });
    window.addEventListener("pointerleave", handlePointerLeave, { passive: true });
    document.addEventListener("visibilitychange", handleVisibility);
    reducedMotionQuery.addEventListener("change", handleMotionPref);

    return () => {
      stopLoop();
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerleave", handlePointerLeave);
      document.removeEventListener("visibilitychange", handleVisibility);
      reducedMotionQuery.removeEventListener("change", handleMotionPref);
    };
  }, []);

  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none fixed inset-0 overflow-hidden bg-[#050505] ${className}`}
    >
      {/* Static CSS atmospheric fallback for reduced-motion or canvas-less environments */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 65% 50% at 24% 52%, rgba(139, 92, 246, 0.14), rgba(5, 5, 5, 0) 68%), radial-gradient(ellipse 55% 45% at 78% 72%, rgba(255, 255, 255, 0.04), rgba(5, 5, 5, 0) 62%), #050505",
        }}
      />
      <canvas ref={canvasRef} className="relative block h-full w-full" />
      {/* Subtle cinematic vignette for crystal-clear form legibility */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 75% 75% at 50% 50%, rgba(5, 5, 5, 0.08) 0%, rgba(5, 5, 5, 0.56) 72%, rgba(5, 5, 5, 0.9) 100%)",
        }}
      />
      {/* Gentle bottom & top edge fades */}
      <div className="absolute inset-x-0 top-0 h-28 bg-gradient-to-b from-[#050505]/80 to-transparent" />
      <div className="absolute inset-x-0 bottom-0 h-28 bg-gradient-to-t from-[#050505]/85 to-transparent" />
    </div>
  );
}

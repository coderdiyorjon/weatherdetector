(() => {
  const sceneEl = document.querySelector('[data-weather-scene]');
  const canvas = document.querySelector('[data-weather-canvas]');
  if (!sceneEl || !canvas) {
    return;
  }

  const ctx = canvas.getContext('2d');
  if (!ctx) {
    return;
  }

  const transitionEl = sceneEl.querySelector('[data-sky-transition]');
  const backdropEl = sceneEl.querySelector('.sky-backdrop');
  const STORAGE_KEY = 'weatherdetector:lastSky';
  const reducedMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  const LEAF_COLORS = ['#4ade80', '#86efac', '#fbbf24', '#fb923c', '#a3e635'];

  const readConfig = () => ({
    theme: sceneEl.dataset.weatherTheme || 'ambient',
    intensity: sceneEl.dataset.weatherIntensity || 'moderate',
    timeOfDay: sceneEl.dataset.timeOfDay || 'night',
    windSpeed: Math.min(Math.max(Number(sceneEl.dataset.windSpeed) || 2, 0), 25),
    cloudiness: Math.min(Math.max(Number(sceneEl.dataset.cloudiness) || 0, 0), 100),
  });

  // Smooth cross-page sky gradient fade when searching different cities.
  const applySkyTransition = () => {
    if (!backdropEl || !transitionEl || reducedMotionQuery.matches) {
      return;
    }
    try {
      const previousBg = window.sessionStorage.getItem(STORAGE_KEY);
      const currentBg = window.getComputedStyle(backdropEl).backgroundImage;
      if (previousBg && previousBg !== currentBg) {
        transitionEl.style.backgroundImage = previousBg;
        transitionEl.classList.add('is-fading');
        window.requestAnimationFrame(() => {
          window.requestAnimationFrame(() => {
            transitionEl.classList.remove('is-fading');
          });
        });
      }
      if (currentBg && currentBg !== 'none') {
        window.sessionStorage.setItem(STORAGE_KEY, currentBg);
      }
    } catch {
      // Ignore storage access restrictions in private browsing modes.
    }
  };

  let config = readConfig();
  let width = 0;
  let height = 0;
  let dpr = 1;
  let rafId = null;
  let lastTimestamp = 0;
  let particles = [];
  let puddlesRipples = [];
  let windGusts = [];
  let shootingStar = null;
  let nextShootingStarAt = 7;
  let nextRippleAt = 0.25;
  let lightningFlash = 0;
  let lightningBolt = null;
  let nextLightningAt = 3.8;

  const rand = (min, max) => min + Math.random() * (max - min);
  const isMobile = () => width < 640;

  const deviceScale = () => {
    const mobileFactor = isMobile() ? 0.58 : 1;
    const cpuFactor =
      typeof navigator.hardwareConcurrency === 'number' && navigator.hardwareConcurrency <= 4
        ? 0.8
        : 1;
    return mobileFactor * cpuFactor;
  };

  const intensityMultiplier = () => {
    if (config.intensity === 'light') return 0.65;
    if (config.intensity === 'heavy') return 1.4;
    return 1;
  };

  const resizeCanvas = () => {
    width = window.innerWidth;
    height = window.innerHeight;
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.floor(width * dpr));
    canvas.height = Math.max(1, Math.floor(height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  };

  const spawnRipple = () => {
    const zones = [
      { xMin: width * 0.12, xMax: width * 0.24, y: height - 19 },
      { xMin: width * 0.39, xMax: width * 0.53, y: height - 26 },
      { xMin: width * 0.78, xMax: width * 0.89, y: height - 20 },
    ];
    const zone = zones[Math.floor(Math.random() * zones.length)];
    puddlesRipples.push({
      x: rand(zone.xMin, zone.xMax),
      y: zone.y + rand(-3, 3),
      radius: 2,
      maxRadius: rand(14, 26),
      alpha: 0.55,
    });
  };

  const createParticles = () => {
    particles = [];
    puddlesRipples = [];
    windGusts = [];
    shootingStar = null;
    lightningBolt = null;
    lightningFlash = 0;
    sceneEl.style.setProperty('--lightning-opacity', '0');

    const scale = deviceScale();
    const mult = intensityMultiplier();
    const windRatio = Math.min(config.windSpeed / 12, 1.5);

    if (config.theme === 'rain' || config.theme === 'thunderstorm') {
      const baseCount = config.theme === 'thunderstorm' ? 140 : 96;
      const count = Math.round(baseCount * mult * scale);
      for (let i = 0; i < count; i += 1) {
        const z = rand(0.35, 1);
        particles.push({
          kind: 'rain',
          x: rand(-width * 0.2, width * 1.2),
          y: rand(-height, height),
          z,
          len: (13 + z * 18) * (config.theme === 'thunderstorm' ? 1.18 : 1),
          speedY: (470 + z * 510) * (config.theme === 'thunderstorm' ? 1.15 : 1),
          speedX: (42 + windRatio * 115) * (0.65 + z * 0.5),
          alpha: 0.28 + z * 0.36,
          width: 1.1 + z * 1.1,
        });
      }
      for (let i = 0; i < 4; i += 1) {
        spawnRipple();
      }
      return;
    }

    if (config.theme === 'snow') {
      const count = Math.round(88 * mult * scale);
      for (let i = 0; i < count; i += 1) {
        const z = rand(0.22, 1);
        particles.push({
          kind: 'snow',
          crystal: i % 4 === 0 && z > 0.55,
          x: rand(0, width),
          y: rand(-height, height),
          z,
          radius: 1.6 + z * 3.8,
          speedY: 26 + z * 62,
          driftX: 8 + windRatio * 30 * (0.6 + z * 0.5),
          swayAmp: 10 + z * 18,
          swayFreq: rand(0.6, 1.5),
          phase: rand(0, Math.PI * 2),
          angle: rand(0, Math.PI * 2),
          spin: rand(-1.1, 1.1),
          alpha: 0.45 + z * 0.45,
        });
      }
      return;
    }

    if (config.theme === 'windy') {
      const leafCount = Math.round(22 * mult * scale);
      for (let i = 0; i < leafCount; i += 1) {
        const z = rand(0.4, 1);
        particles.push({
          kind: 'leaf',
          x: rand(-width * 0.1, width),
          y: rand(height * 0.08, height * 0.88),
          z,
          size: 6 + z * 7,
          speedX: (150 + z * 190) * (0.8 + windRatio * 0.45),
          speedY: rand(12, 42),
          swayAmp: rand(18, 42),
          swayFreq: rand(1.1, 2.2),
          phase: rand(0, Math.PI * 2),
          angle: rand(0, Math.PI * 2),
          spin: rand(-3.5, 3.5),
          color: LEAF_COLORS[i % LEAF_COLORS.length],
          alpha: 0.55 + z * 0.35,
        });
      }

      const gustCount = isMobile() ? 4 : 7;
      for (let i = 0; i < gustCount; i += 1) {
        windGusts.push({
          x: rand(-width * 0.4, width),
          y: rand(height * 0.14, height * 0.78),
          len: rand(120, 230),
          speedX: rand(260, 420) * (0.85 + windRatio * 0.35),
          amp: rand(8, 18),
          alpha: rand(0.18, 0.34),
          curl: i % 2 === 0,
        });
      }
    }

    if (config.theme === 'sleet') {
      const count = Math.round(98 * mult * scale);
      for (let i = 0; i < count; i += 1) {
        const z = rand(0.3, 1);
        particles.push({
          kind: i % 3 === 0 ? 'hail' : 'sleet',
          x: rand(-width * 0.15, width * 1.15),
          y: rand(-height, height),
          z,
          radius: 1.8 + z * 2.2,
          len: 10 + z * 14,
          speedY: i % 3 === 0 ? 330 + z * 340 : 430 + z * 400,
          speedX: (38 + windRatio * 90) * (0.6 + z * 0.5),
          angle: rand(0, Math.PI * 2),
          spin: rand(-5, 5),
          alpha: 0.34 + z * 0.42,
        });
      }
      return;
    }

    if (config.theme === 'fog') {
      const count = Math.round(16 * scale);
      for (let i = 0; i < count; i += 1) {
        const z = rand(0.3, 1);
        particles.push({
          kind: 'fog',
          x: rand(-160, width + 160),
          y: rand(height * 0.16, height * 0.92),
          radius: rand(95, 200),
          speedX: (10 + z * 16) * (i % 2 === 0 ? 1 : -0.6),
          alpha: rand(0.03, 0.06),
          phase: rand(0, Math.PI * 2),
        });
      }
      return;
    }

    if (
      config.timeOfDay === 'night' &&
      (config.theme === 'clear' ||
        config.theme === 'partly-cloudy' ||
        config.theme === 'ambient' ||
        config.theme === 'windy')
    ) {
      const baseStars =
        config.theme === 'clear' ? 85 : config.theme === 'partly-cloudy' ? 52 : 38;
      const count = Math.round(baseStars * scale);
      for (let i = 0; i < count; i += 1) {
        particles.push({
          kind: 'star',
          sparkle: i % 9 === 0,
          x: rand(0, width),
          y: rand(0, height * 0.78),
          radius: rand(0.9, 2.2),
          baseAlpha: rand(0.28, 0.88),
          phase: rand(0, Math.PI * 2),
          speed: rand(0.7, 2.2),
          warm: i % 6 === 0,
        });
      }
      return;
    }

    if (
      config.timeOfDay !== 'night' &&
      (config.theme === 'clear' || config.theme === 'partly-cloudy')
    ) {
      const count = Math.round((config.theme === 'clear' ? 24 : 15) * scale);
      for (let i = 0; i < count; i += 1) {
        const z = rand(0.3, 1);
        particles.push({
          kind: 'mote',
          x: rand(0, width),
          y: rand(0, height),
          radius: 1.8 + z * 2.8,
          speedY: -(6 + z * 11),
          speedX: rand(-6, 10) + windRatio * 4,
          phase: rand(0, Math.PI * 2),
          alpha: 0.18 + z * 0.28,
        });
      }
    }
  };

  const spawnLightning = () => {
    const startX = rand(width * 0.14, width * 0.86);
    const startY = rand(height * 0.03, height * 0.15);
    const segments = [];
    let cx = startX;
    let cy = startY;
    const steps = 6 + Math.floor(Math.random() * 4);
    for (let i = 0; i < steps; i += 1) {
      const nx = cx + rand(-38, 38);
      const ny = cy + rand(22, 42);
      segments.push({ x1: cx, y1: cy, x2: nx, y2: ny });
      if (i > 0 && i < steps - 1 && Math.random() < 0.4) {
        const bx = nx + rand(-42, 42);
        const by = ny + rand(18, 34);
        segments.push({ x1: nx, y1: ny, x2: bx, y2: by, branch: true });
      }
      cx = nx;
      cy = ny;
    }
    lightningBolt = { segments, life: 0.3, maxLife: 0.3 };
    lightningFlash = Math.random() < 0.5 ? 0.34 : 0.24;
  };

  const drawCrystalSnowflake = (x, y, radius, angle, alpha) => {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(angle);
    ctx.strokeStyle = `rgba(255, 255, 255, ${alpha.toFixed(3)})`;
    ctx.lineWidth = 1.25;
    ctx.lineCap = 'round';
    for (let arm = 0; arm < 3; arm += 1) {
      ctx.rotate(Math.PI / 3);
      ctx.beginPath();
      ctx.moveTo(-radius, 0);
      ctx.lineTo(radius, 0);
      ctx.stroke();
    }
    ctx.restore();
  };

  const drawCartoonLeaf = (p) => {
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.rotate(p.angle);
    ctx.globalAlpha = p.alpha;
    ctx.fillStyle = p.color;
    ctx.beginPath();
    ctx.moveTo(-p.size, 0);
    ctx.quadraticCurveTo(0, -p.size * 0.72, p.size, 0);
    ctx.quadraticCurveTo(0, p.size * 0.72, -p.size, 0);
    ctx.fill();

    ctx.strokeStyle = 'rgba(255, 255, 255, 0.38)';
    ctx.lineWidth = 0.9;
    ctx.beginPath();
    ctx.moveTo(-p.size * 0.75, 0);
    ctx.lineTo(p.size * 0.75, 0);
    ctx.stroke();
    ctx.restore();
  };

  const drawWindGust = (g) => {
    ctx.save();
    ctx.strokeStyle = `rgba(241, 245, 249, ${g.alpha.toFixed(3)})`;
    ctx.lineWidth = 2;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(g.x, g.y);
    ctx.bezierCurveTo(
      g.x + g.len * 0.33,
      g.y - g.amp,
      g.x + g.len * 0.66,
      g.y + g.amp,
      g.x + g.len,
      g.y
    );
    if (g.curl) {
      ctx.arc(g.x + g.len, g.y - 7, 7, Math.PI * 0.5, Math.PI * 1.9, true);
    }
    ctx.stroke();
    ctx.restore();
  };

  const update = (dt, elapsed) => {
    for (let i = 0; i < particles.length; i += 1) {
      const p = particles[i];

      if (p.kind === 'rain') {
        p.x += p.speedX * dt;
        p.y += p.speedY * dt;
        if (p.y > height + 18) {
          p.y = rand(-80, -15);
          p.x = rand(-width * 0.2, width * 1.15);
        }
      } else if (p.kind === 'snow') {
        p.y += p.speedY * dt;
        p.x += (p.driftX + Math.sin(elapsed * p.swayFreq + p.phase) * p.swayAmp) * dt;
        p.angle += p.spin * dt;
        if (p.y > height - 10) {
          p.y = -12;
          p.x = rand(0, width);
        }
        if (p.x > width + 16) p.x = -16;
        if (p.x < -16) p.x = width + 16;
      } else if (p.kind === 'leaf') {
        p.x += p.speedX * dt;
        p.y += (p.speedY + Math.sin(elapsed * p.swayFreq + p.phase) * p.swayAmp) * dt;
        p.angle += p.spin * dt;
        if (p.x > width + 30) {
          p.x = -30;
          p.y = rand(height * 0.06, height * 0.85);
        }
        if (p.y > height + 24) {
          p.y = rand(height * 0.06, height * 0.45);
        }
      } else if (p.kind === 'sleet' || p.kind === 'hail') {
        p.x += p.speedX * dt;
        p.y += p.speedY * dt;
        p.angle += p.spin * dt;
        if (p.y > height + 16) {
          p.y = rand(-60, -12);
          p.x = rand(-width * 0.15, width * 1.1);
        }
      } else if (p.kind === 'fog') {
        p.x += p.speedX * dt;
        if (p.x > width + p.radius) p.x = -p.radius;
        if (p.x < -p.radius) p.x = width + p.radius;
      } else if (p.kind === 'mote') {
        p.y += p.speedY * dt;
        p.x += (p.speedX + Math.sin(elapsed * 0.7 + p.phase) * 6) * dt;
        if (p.y < -20) {
          p.y = height + 20;
          p.x = rand(0, width);
        }
        if (p.x > width + 20) p.x = -20;
        if (p.x < -20) p.x = width + 20;
      }
    }

    for (let i = 0; i < windGusts.length; i += 1) {
      const g = windGusts[i];
      g.x += g.speedX * dt;
      if (g.x > width + 60) {
        g.x = -g.len - rand(40, 220);
        g.y = rand(height * 0.12, height * 0.78);
      }
    }

    if (config.theme === 'rain' || config.theme === 'thunderstorm' || config.theme === 'sleet') {
      if (elapsed >= nextRippleAt && puddlesRipples.length < 18) {
        spawnRipple();
        nextRippleAt = elapsed + (config.theme === 'thunderstorm' ? 0.16 : 0.28);
      }
      for (let i = puddlesRipples.length - 1; i >= 0; i -= 1) {
        const r = puddlesRipples[i];
        r.radius += 22 * dt;
        r.alpha -= 0.52 * dt;
        if (r.alpha <= 0 || r.radius >= r.maxRadius) {
          puddlesRipples.splice(i, 1);
        }
      }
    }

    if (config.theme === 'clear' && config.timeOfDay === 'night') {
      if (!shootingStar && elapsed >= nextShootingStarAt) {
        shootingStar = {
          x: rand(width * 0.15, width * 0.75),
          y: rand(height * 0.06, height * 0.3),
          vx: rand(420, 620),
          vy: rand(140, 240),
          life: 0.65,
          maxLife: 0.65,
        };
        nextShootingStarAt = elapsed + rand(11, 20);
      }
      if (shootingStar) {
        shootingStar.x += shootingStar.vx * dt;
        shootingStar.y += shootingStar.vy * dt;
        shootingStar.life -= dt;
        if (shootingStar.life <= 0) {
          shootingStar = null;
        }
      }
    }

    if (config.theme === 'thunderstorm') {
      if (elapsed >= nextLightningAt) {
        spawnLightning();
        nextLightningAt = elapsed + rand(4.0, 9.5);
      }
      if (lightningFlash > 0) {
        lightningFlash = Math.max(0, lightningFlash - dt * 1.15);
        sceneEl.style.setProperty('--lightning-opacity', lightningFlash.toFixed(3));
      }
      if (lightningBolt) {
        lightningBolt.life -= dt;
        if (lightningBolt.life <= 0) {
          lightningBolt = null;
        }
      }
    }
  };

  const draw = (elapsed) => {
    ctx.clearRect(0, 0, width, height);

    if (lightningBolt) {
      const boltAlpha = (lightningBolt.life / lightningBolt.maxLife) * 0.92;
      ctx.save();
      ctx.strokeStyle = `rgba(254, 249, 195, ${boltAlpha.toFixed(3)})`;
      ctx.shadowColor = 'rgba(125, 211, 252, 0.9)';
      ctx.shadowBlur = 18;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      for (let i = 0; i < lightningBolt.segments.length; i += 1) {
        const seg = lightningBolt.segments[i];
        ctx.lineWidth = seg.branch ? 1.6 : 3.2;
        ctx.beginPath();
        ctx.moveTo(seg.x1, seg.y1);
        ctx.lineTo(seg.x2, seg.y2);
        ctx.stroke();
      }
      ctx.restore();
    }

    for (let i = 0; i < windGusts.length; i += 1) {
      drawWindGust(windGusts[i]);
    }

    for (let i = 0; i < particles.length; i += 1) {
      const p = particles[i];

      if (p.kind === 'rain') {
        const ratio = p.speedX / p.speedY;
        ctx.strokeStyle = `rgba(186, 230, 253, ${p.alpha.toFixed(3)})`;
        ctx.lineWidth = p.width;
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(p.x - p.len * ratio, p.y - p.len);
        ctx.stroke();
      } else if (p.kind === 'snow') {
        if (p.crystal) {
          drawCrystalSnowflake(p.x, p.y, p.radius * 1.3, p.angle, p.alpha);
        } else {
          ctx.fillStyle = `rgba(255, 255, 255, ${p.alpha.toFixed(3)})`;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
          ctx.fill();
        }
      } else if (p.kind === 'leaf') {
        drawCartoonLeaf(p);
      } else if (p.kind === 'sleet') {
        const ratio = p.speedX / p.speedY;
        ctx.strokeStyle = `rgba(207, 232, 255, ${p.alpha.toFixed(3)})`;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(p.x - p.len * ratio, p.y - p.len);
        ctx.stroke();
      } else if (p.kind === 'hail') {
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.angle);
        ctx.fillStyle = `rgba(224, 242, 254, ${p.alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.moveTo(0, -p.radius);
        ctx.lineTo(p.radius * 0.85, 0);
        ctx.lineTo(0, p.radius);
        ctx.lineTo(-p.radius * 0.85, 0);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      } else if (p.kind === 'fog') {
        const pulse = 0.85 + 0.15 * Math.sin(elapsed * 0.35 + p.phase);
        const grad = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.radius);
        grad.addColorStop(0, `rgba(226, 232, 240, ${(p.alpha * pulse).toFixed(3)})`);
        grad.addColorStop(1, 'rgba(226, 232, 240, 0)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
        ctx.fill();
      } else if (p.kind === 'star') {
        const twinkle = 0.62 + 0.38 * Math.sin(elapsed * p.speed + p.phase);
        const alpha = p.baseAlpha * twinkle;
        ctx.fillStyle = p.warm
          ? `rgba(254, 243, 199, ${alpha.toFixed(3)})`
          : `rgba(241, 245, 249, ${alpha.toFixed(3)})`;
        if (p.sparkle) {
          const r = p.radius * 2.1;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y - r);
          ctx.lineTo(p.x + r * 0.35, p.y - r * 0.35);
          ctx.lineTo(p.x + r, p.y);
          ctx.lineTo(p.x + r * 0.35, p.y + r * 0.35);
          ctx.lineTo(p.x, p.y + r);
          ctx.lineTo(p.x - r * 0.35, p.y + r * 0.35);
          ctx.lineTo(p.x - r, p.y);
          ctx.lineTo(p.x - r * 0.35, p.y - r * 0.35);
          ctx.closePath();
          ctx.fill();
        } else {
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
          ctx.fill();
        }
      } else if (p.kind === 'mote') {
        const pulse = 0.65 + 0.35 * Math.sin(elapsed * 1.1 + p.phase);
        const grad = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.radius * 2.4);
        grad.addColorStop(0, `rgba(254, 240, 138, ${(p.alpha * pulse).toFixed(3)})`);
        grad.addColorStop(1, 'rgba(254, 240, 138, 0)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.radius * 2.4, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    for (let i = 0; i < puddlesRipples.length; i += 1) {
      const r = puddlesRipples[i];
      ctx.strokeStyle = `rgba(186, 230, 253, ${Math.max(0, r.alpha).toFixed(3)})`;
      ctx.lineWidth = 1.15;
      ctx.beginPath();
      ctx.ellipse(r.x, r.y, r.radius, r.radius * 0.28, 0, 0, Math.PI * 2);
      ctx.stroke();
    }

    if (shootingStar) {
      const progress = shootingStar.life / shootingStar.maxLife;
      const tailX = shootingStar.x - shootingStar.vx * 0.12;
      const tailY = shootingStar.y - shootingStar.vy * 0.12;
      const grad = ctx.createLinearGradient(shootingStar.x, shootingStar.y, tailX, tailY);
      grad.addColorStop(0, `rgba(248, 250, 252, ${(0.82 * progress).toFixed(3)})`);
      grad.addColorStop(1, 'rgba(248, 250, 252, 0)');
      ctx.strokeStyle = grad;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(shootingStar.x, shootingStar.y);
      ctx.lineTo(tailX, tailY);
      ctx.stroke();
    }
  };

  const stopLoop = () => {
    if (rafId !== null) {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
    sceneEl.dataset.paused = 'true';
  };

  const tick = (timestamp) => {
    if (document.hidden || reducedMotionQuery.matches) {
      stopLoop();
      return;
    }
    if (!lastTimestamp) {
      lastTimestamp = timestamp;
    }
    const dt = Math.min((timestamp - lastTimestamp) / 1000, 0.05);
    lastTimestamp = timestamp;
    const elapsed = timestamp / 1000;

    update(dt, elapsed);
    draw(elapsed);
    rafId = window.requestAnimationFrame(tick);
  };

  const startLoop = () => {
    if (document.hidden) {
      stopLoop();
      return;
    }
    if (reducedMotionQuery.matches) {
      stopLoop();
      draw(0);
      return;
    }
    sceneEl.dataset.paused = 'false';
    if (rafId === null) {
      lastTimestamp = 0;
      rafId = window.requestAnimationFrame(tick);
    }
  };

  let resizeTimer = null;
  window.addEventListener('resize', () => {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(() => {
      resizeCanvas();
      createParticles();
      draw(performance.now() / 1000);
    }, 140);
  });

  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      stopLoop();
    } else {
      startLoop();
    }
  });

  reducedMotionQuery.addEventListener('change', () => {
    createParticles();
    startLoop();
  });

  window.WeatherScene = {
    refresh() {
      config = readConfig();
      createParticles();
      startLoop();
    },
  };

  applySkyTransition();
  resizeCanvas();
  createParticles();
  startLoop();
})();

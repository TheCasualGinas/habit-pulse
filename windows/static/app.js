(() => {
  'use strict';

  // ---------- STATE ----------
  const state = {
    live: null,
    player: null,
    devices: [],
    local_device_id: '',
    selectedDeviceId: 'all',
    habits: [],
    today_usage: [],
    habit_sessions: [],
    sessions: [],
    sessionTab: 'habit',
    settings: { idle_threshold_sec: 180, sound_enabled: true, update_feed_url: '' },
    system: null,
    today_str: '',
    filterDate: '',
    filterApp: '',
    completedTodayIds: new Set(),
    fullMaxedTodayIds: new Set(),
    day14CompletedIds: new Set(),
    initializedCompletionSet: false,
    lastEngagedHabitId: null,
    lastMessageAt: 0,
  };

  // ---------- DOM REFS ----------
  const el = {
    playerLevel: document.getElementById('player-level'),
    playerXpText: document.getElementById('player-xp-text'),
    playerXpFill: document.getElementById('player-xp-fill'),
    idleSelect: document.getElementById('idle-select'),
    syncBtn: document.getElementById('sync-btn'),
    devicePills: document.getElementById('device-pills'),
    deviceBarSyncBtn: document.getElementById('device-bar-sync-btn'),
    usagePanelTitle: document.getElementById('usage-panel-title'),
    startupToggle: document.getElementById('startup-toggle'),
    updateBtn: document.getElementById('update-btn'),
    updateBtnText: document.getElementById('update-btn-text'),
    updateBanner: document.getElementById('update-banner'),
    updateBannerText: document.getElementById('update-banner-text'),
    bannerOpenUpdate: document.getElementById('banner-open-update'),
    soundToggle: document.getElementById('sound-toggle'),
    soundIcon: document.getElementById('sound-icon'),
    btnNewHabit: document.getElementById('btn-new-habit'),

    liveRadar: document.getElementById('live-radar'),
    liveStatusChip: document.getElementById('live-status-chip'),
    liveStatusText: document.getElementById('live-status-text'),
    liveAppName: document.getElementById('live-app-name'),
    habitEngagedPill: document.getElementById('habit-engaged-pill'),
    liveWindowTitle: document.getElementById('live-window-title'),
    liveSessionTimer: document.getElementById('live-session-timer'),
    todayTotalTimer: document.getElementById('today-total-timer'),
    idleCounterText: document.getElementById('idle-counter-text'),
    idleBarFill: document.getElementById('idle-bar-fill'),

    habitsCount: document.getElementById('habits-count'),
    habitsGrid: document.getElementById('habits-grid'),
    usageList: document.getElementById('usage-list'),
    usageDateChip: document.getElementById('usage-date-chip'),
    sessionList: document.getElementById('session-list'),
    sessionTabs: document.getElementById('session-tabs'),
    sessionDateFilter: document.getElementById('session-date-filter'),
    sessionAppFilter: document.getElementById('session-app-filter'),

    modal: document.getElementById('habit-modal'),
    modalTitle: document.getElementById('modal-title'),
    modalClose: document.getElementById('modal-close'),
    modalCancel: document.getElementById('modal-cancel'),
    habitForm: document.getElementById('habit-form'),
    habitId: document.getElementById('habit-id'),
    habitName: document.getElementById('habit-name'),
    habitProcess: document.getElementById('habit-process'),
    habitExePath: document.getElementById('habit-exe-path'),
    habitBasicGoal: document.getElementById('habit-basic-goal'),
    habitGoal: document.getElementById('habit-goal'),
    habitStartDate: document.getElementById('habit-start-date'),
    habitTrackMode: document.getElementById('habit-track-mode'),
    appPickerChips: document.getElementById('app-picker-chips'),
    iconPicker: document.getElementById('icon-picker'),
    colorPicker: document.getElementById('color-picker'),

    toastContainer: document.getElementById('toast-container'),
    fxCanvas: document.getElementById('fx-canvas'),

    updateModal: document.getElementById('update-modal'),
    updateModalClose: document.getElementById('update-modal-close'),
    updateModalLater: document.getElementById('update-modal-later'),
    updCurrentVer: document.getElementById('upd-current-ver'),
    updLatestVer: document.getElementById('upd-latest-ver'),
    updateFeedInput: document.getElementById('update-feed-input'),
    btnCheckUpdate: document.getElementById('btn-check-update'),
    updateStatusBox: document.getElementById('update-status-box'),
    updateStatusMsg: document.getElementById('update-status-msg'),
    updateNotesBox: document.getElementById('update-notes-box'),
    updateProgressWrap: document.getElementById('update-progress-wrap'),
    updateProgressLabel: document.getElementById('update-progress-label'),
    updateProgressPct: document.getElementById('update-progress-pct'),
    updateProgressFill: document.getElementById('update-progress-fill'),
    sysDataDir: document.getElementById('sys-data-dir'),
    btnConfirmUpdate: document.getElementById('btn-confirm-update'),

    syncModal: document.getElementById('sync-modal'),
    syncModalClose: document.getElementById('sync-modal-close'),
    syncModalDone: document.getElementById('sync-modal-done'),
    syncModeTabs: document.getElementById('sync-mode-tabs'),
    syncPaneSyncthing: document.getElementById('sync-pane-syncthing'),
    syncPaneCloud: document.getElementById('sync-pane-cloud'),
    syncPaneLan: document.getElementById('sync-pane-lan'),
    syncthingDirInput: document.getElementById('syncthing-dir-input'),
    btnBrowseSyncthing: document.getElementById('btn-browse-syncthing'),
    syncthingStatusBox: document.getElementById('syncthing-status-box'),
    btnRunFolderSync: document.getElementById('btn-run-folder-sync'),
    cloudUrlInput: document.getElementById('cloud-url-input'),
    cloudPinInput: document.getElementById('cloud-pin-input'),
    cloudStatusBox: document.getElementById('cloud-status-box'),
    btnRunCloudSync: document.getElementById('btn-run-cloud-sync'),
    syncHubUrl: document.getElementById('sync-hub-url'),
    syncHubPin: document.getElementById('sync-hub-pin'),
    btnCopySyncUrl: document.getElementById('btn-copy-sync-url'),
    btnRegenPin: document.getElementById('btn-regen-pin'),
    syncDevicesList: document.getElementById('sync-devices-list'),
  };

  let selectedIcon = '🎵';
  let selectedColor = '#10F5A0';

  // ---------- FORMATTERS ----------
  function pad2(n) {
    return String(Math.floor(n)).padStart(2, '0');
  }

  function fmtHMS(totalSec) {
    const s = Math.max(0, Math.floor(totalSec || 0));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    return `${pad2(h)}:${pad2(m)}:${pad2(sec)}`;
  }

  function fmtCompact(totalSec) {
    const s = Math.max(0, Math.floor(totalSec || 0));
    if (s < 60) return `${s}s`;
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    if (h > 0) return `${h}h ${m}m`;
    return sec > 0 && m < 10 ? `${m}m ${sec}s` : `${m}m`;
  }

  function fmtClock(ts) {
    if (!ts) return '--:--:--';
    const d = new Date(ts * 1000);
    return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function prettyAppName(proc) {
    if (!proc) return '';
    return proc.replace(/\.exe$/i, '');
  }

  // ---------- SOUND FX (WEB AUDIO SYNTH) ----------
  let audioCtx = null;
  function playTone(notes) {
    if (!state.settings.sound_enabled) return;
    try {
      if (!audioCtx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return;
        audioCtx = new AC();
      }
      const now = audioCtx.currentTime;
      notes.forEach(([freq, startOffset, duration, type = 'triangle', gainVal = 0.08]) => {
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = type;
        osc.frequency.setValueAtTime(freq, now + startOffset);
        gain.gain.setValueAtTime(0.0001, now + startOffset);
        gain.gain.exponentialRampToValueAtTime(gainVal, now + startOffset + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + startOffset + duration);
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start(now + startOffset);
        osc.stop(now + startOffset + duration + 0.02);
      });
    } catch (_) {
      // Ignore autoplay blocks
    }
  }

  function playEngageSound() {
    playTone([
      [523.25, 0, 0.12, 'sine', 0.06],
      [659.25, 0.08, 0.16, 'sine', 0.07],
    ]);
  }

  function playQuestCompleteSound() {
    playTone([
      [523.25, 0, 0.14, 'triangle', 0.09],
      [659.25, 0.1, 0.14, 'triangle', 0.09],
      [783.99, 0.2, 0.18, 'triangle', 0.09],
      [1046.5, 0.32, 0.32, 'sine', 0.11],
    ]);
  }

  // ---------- CANVAS PARTICLE FX ----------
  const fx = {
    ctx: el.fxCanvas.getContext('2d'),
    particles: [],
    rafId: null,
  };

  function resizeCanvas() {
    el.fxCanvas.width = window.innerWidth;
    el.fxCanvas.height = window.innerHeight;
  }
  window.addEventListener('resize', resizeCanvas);
  resizeCanvas();

  function spawnCelebration(color = '#10F5A0', count = 64) {
    const cx = window.innerWidth * 0.5;
    const cy = window.innerHeight * 0.34;
    const palette = [color, '#FFB800', '#00E5FF', '#FFFFFF'];
    for (let i = 0; i < count; i++) {
      const angle = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.5;
      const speed = 3 + Math.random() * 8;
      fx.particles.push({
        x: cx + (Math.random() - 0.5) * 80,
        y: cy + (Math.random() - 0.5) * 30,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 3.5,
        size: 4 + Math.random() * 5,
        color: palette[i % palette.length],
        alpha: 1,
        rot: Math.random() * Math.PI,
        vrot: (Math.random() - 0.5) * 0.2,
      });
    }
    if (!fx.rafId) animateParticles();
  }

  function animateParticles() {
    const { ctx, particles } = fx;
    ctx.clearRect(0, 0, el.fxCanvas.width, el.fxCanvas.height);
    for (let i = particles.length - 1; i >= 0; i--) {
      const p = particles[i];
      p.x += p.vx;
      p.y += p.vy;
      p.vy += 0.18;
      p.rot += p.vrot;
      p.alpha -= 0.014;
      if (p.alpha <= 0) {
        particles.splice(i, 1);
        continue;
      }
      ctx.save();
      ctx.globalAlpha = p.alpha;
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot);
      ctx.fillStyle = p.color;
      ctx.fillRect(-p.size / 2, -p.size / 2, p.size, p.size);
      ctx.restore();
    }
    if (particles.length > 0) {
      fx.rafId = requestAnimationFrame(animateParticles);
    } else {
      fx.rafId = null;
      ctx.clearRect(0, 0, el.fxCanvas.width, el.fxCanvas.height);
    }
  }

  // ---------- TOASTS ----------
  function showToast(msg, variant = '') {
    const node = document.createElement('div');
    node.className = `toast ${variant}`;
    node.textContent = msg;
    el.toastContainer.appendChild(node);
    setTimeout(() => {
      node.style.opacity = '0';
      node.style.transform = 'translateY(8px)';
      node.style.transition = 'all 0.25s ease';
      setTimeout(() => node.remove(), 260);
    }, 3400);
  }

  // ---------- RENDERERS ----------
  function renderPlayerHUD() {
    const p = state.player;
    if (!p) return;
    el.playerLevel.textContent = p.level;
    el.playerXpText.textContent = `${p.level_xp.toLocaleString()} / ${p.level_xp_max.toLocaleString()} XP`;
    const pct = Math.min(100, (p.level_xp / p.level_xp_max) * 100);
    el.playerXpFill.style.width = `${pct}%`;
    el.todayTotalTimer.textContent = fmtHMS(p.today_total_sec);
  }

  function renderLiveRadar() {
    const live = state.live;
    if (!live) return;

    const engagedHabit = state.habits.find((h) => h.is_running);

    if (live.is_idle) {
      el.liveRadar.classList.add('is-idle');
      el.liveRadar.classList.remove('habit-engaged');
      el.liveStatusChip.classList.add('idle');
      el.liveStatusText.textContent = 'IDLE • SESSION ENDED';
      el.liveAppName.textContent = 'No input detected (AFK)';
      el.liveWindowTitle.textContent = live.status_note || 'Move mouse or type to start a new session';
      el.habitEngagedPill.classList.add('hidden');
      el.liveSessionTimer.textContent = '00:00:00';
      state.lastEngagedHabitId = null;
    } else {
      el.liveRadar.classList.remove('is-idle');
      el.liveStatusChip.classList.remove('idle');
      el.liveStatusText.textContent = engagedHabit ? 'HABIT TIMER LIVE' : 'TRACKING LIVE';
      el.liveAppName.textContent = engagedHabit
        ? `${engagedHabit.name} (${engagedHabit.process_name})`
        : live.process_name || 'Desktop';
      el.liveWindowTitle.textContent = engagedHabit
        ? `Foreground: ${live.process_name || 'Desktop'} — ${live.window_title || ''}`
        : live.window_title || live.exe_path || 'Active window';
      el.liveSessionTimer.textContent = fmtHMS(
        engagedHabit ? engagedHabit.live_session_sec : live.session_elapsed_sec
      );

      if (engagedHabit) {
        el.liveRadar.classList.add('habit-engaged');
        el.liveRadar.style.setProperty('--engaged-color', engagedHabit.color);
        el.habitEngagedPill.classList.remove('hidden');
        el.habitEngagedPill.textContent = `${engagedHabit.icon} ${engagedHabit.name.toUpperCase()} • TIMER LIVE`;
        if (state.lastEngagedHabitId !== engagedHabit.id) {
          state.lastEngagedHabitId = engagedHabit.id;
          playEngageSound();
        }
      } else {
        el.liveRadar.classList.remove('habit-engaged');
        el.liveRadar.style.removeProperty('--engaged-color');
        el.habitEngagedPill.classList.add('hidden');
        state.lastEngagedHabitId = null;
      }
    }

    const idleSec = Math.floor(live.idle_seconds || 0);
    const thresh = Math.max(15, live.idle_threshold_sec || 180);
    el.idleCounterText.textContent = `${Math.min(idleSec, thresh)}s / ${thresh}s`;
    el.idleBarFill.style.width = `${Math.min(100, (idleSec / thresh) * 100)}%`;
  }

  function checkCelebrations() {
    if (!state.initializedCompletionSet) {
      state.habits.forEach((h) => {
        if (h.today_completed) state.completedTodayIds.add(h.id);
        if (h.today_full_done) state.fullMaxedTodayIds.add(h.id);
        if (h.day14_completed) state.day14CompletedIds.add(h.id);
      });
      state.initializedCompletionSet = true;
      return;
    }

    state.habits.forEach((h) => {
      if (h.today_completed && !state.completedTodayIds.has(h.id)) {
        state.completedTodayIds.add(h.id);
        spawnCelebration(h.color, 72);
        playQuestCompleteSound();
        const baseLabel = h.in_phase_1
          ? `BASE ${fmtCompact(h.basic_goal_sec)} CLEAR!`
          : `QUEST COMPLETE!`;
        showToast(`✓ ${baseLabel} ${h.icon} ${h.name} (+150 XP)`);
      }
      if (h.today_full_done && !state.fullMaxedTodayIds.has(h.id)) {
        state.fullMaxedTodayIds.add(h.id);
        if (h.in_phase_1 && h.daily_goal_sec > h.basic_goal_sec) {
          spawnCelebration('#FFB800', 90);
          playQuestCompleteSound();
          showToast(`✦ MAX GOAL (${fmtCompact(h.daily_goal_sec)})! ${h.icon} ${h.name} (+100 BONUS XP)`, 'gold');
        }
      }
      if (h.day14_completed && !state.day14CompletedIds.has(h.id)) {
        state.day14CompletedIds.add(h.id);
        spawnCelebration('#FFB800', 110);
        playQuestCompleteSound();
        showToast(`★ MILESTONE DAY 14! Thói quen "${h.name}" đã được thiết lập!`, 'gold');
      }
    });
  }

  function filterBySelectedDevice(items) {
    if (!items) return [];
    if (!state.selectedDeviceId || state.selectedDeviceId === 'all') return items;
    return items.filter((item) => item.device_id === state.selectedDeviceId);
  }

  function platformIcon(platform) {
    return (platform || '').toLowerCase() === 'android' ? '📱' : '💻';
  }

  function renderDeviceBar() {
    const devs = state.devices || [];
    const totalAllSec = devs.reduce((acc, d) => acc + (d.today_total_sec || 0), 0);

    const allPill = `
      <button type="button" class="device-pill ${state.selectedDeviceId === 'all' ? 'active' : ''}" data-device-id="all">
        <span>🌐 ALL DEVICES (${devs.length || 1})</span>
        <span class="dev-time-mini">${fmtCompact(totalAllSec)}</span>
      </button>
    `;

    const devPillsHtml = devs
      .map((d) => {
        const active = state.selectedDeviceId === d.device_id;
        const suffix = d.is_local ? ' (THIS PC)' : '';
        return `
          <button type="button" class="device-pill ${active ? 'active' : ''}" data-device-id="${escapeHtml(d.device_id)}" title="${escapeHtml(d.active_app ? `Active: ${d.active_app}` : d.device_name)}">
            <span class="dev-online-dot ${d.is_online ? 'online' : ''}"></span>
            <span>${platformIcon(d.platform)} ${escapeHtml(d.device_name)}${suffix}</span>
            <span class="dev-time-mini">${fmtCompact(d.today_total_sec)}</span>
          </button>
        `;
      })
      .join('');

    el.devicePills.innerHTML = allPill + devPillsHtml;

    if (state.selectedDeviceId === 'all') {
      el.usagePanelTitle.textContent = 'APP USAGE TODAY (ALL DEVICES)';
    } else {
      const sel = devs.find((d) => d.device_id === state.selectedDeviceId);
      el.usagePanelTitle.textContent = sel
        ? `APP USAGE TODAY — ${sel.device_name.toUpperCase()}`
        : 'APP USAGE TODAY';
    }
  }

  function renderSyncModal() {
    const sync = (state.system && state.system.sync) || {};
    const st = sync.status || {};
    el.syncHubUrl.textContent = sync.primary_url || 'http://127.0.0.1:8765';
    el.syncHubPin.textContent = sync.sync_pin || '—';

    if (document.activeElement !== el.syncthingDirInput && sync.syncthing_dir !== undefined) {
      el.syncthingDirInput.value = sync.syncthing_dir || '';
    }
    if (document.activeElement !== el.cloudUrlInput && sync.cloud_sync_url !== undefined) {
      el.cloudUrlInput.value = sync.cloud_sync_url || '';
    }
    if (document.activeElement !== el.cloudPinInput && sync.cloud_sync_pin !== undefined) {
      el.cloudPinInput.value = sync.cloud_sync_pin || '';
    }

    if (st.folder_status === 'ok') {
      el.syncthingStatusBox.className = 'update-status-box ok';
      el.syncthingStatusBox.textContent = `${st.folder_message} (lúc ${fmtClock(st.folder_last_sync_ts)}). Tự động sync mỗi 25 giây.`;
    } else if (st.folder_status === 'error') {
      el.syncthingStatusBox.className = 'update-status-box err';
      el.syncthingStatusBox.textContent = st.folder_message;
    }

    if (st.cloud_status === 'ok') {
      el.cloudStatusBox.className = 'update-status-box ok';
      el.cloudStatusBox.textContent = `${st.cloud_message} (lúc ${fmtClock(st.cloud_last_sync_ts)}). Tự động sync mỗi 50 giây.`;
    } else if (st.cloud_status === 'error') {
      el.cloudStatusBox.className = 'update-status-box err';
      el.cloudStatusBox.textContent = st.cloud_message;
    }

    const devs = state.devices || [];
    if (devs.length === 0) {
      el.syncDevicesList.innerHTML = '<div class="empty-inline">Chưa có thiết bị nào.</div>';
      return;
    }
    el.syncDevicesList.innerHTML = devs
      .map(
        (d) => `
        <div class="sync-dev-item">
          <div>
            <strong>${platformIcon(d.platform)} ${escapeHtml(d.device_name)}</strong>
            ${d.is_local ? '<span class="dev-tag">THIS PC</span>' : `<span class="dev-tag ${d.platform === 'android' ? 'android' : ''}">${escapeHtml((d.platform || '').toUpperCase())}</span>`}
          </div>
          <div class="timer-digits" style="color:var(--text-1);font-size:0.78rem;">
            ${fmtCompact(d.today_total_sec)} hôm nay • ${d.is_online ? '<span style="color:var(--accent-emerald)">● Online</span>' : 'Offline'}
          </div>
        </div>
      `
      )
      .join('');
  }

  function renderHabits() {
    const habits = filterBySelectedDevice(state.habits || []);
    el.habitsCount.textContent = habits.length;

    if (habits.length === 0) {
      el.habitsGrid.innerHTML = `
        <div class="empty-habits">
          <h3>Chưa có Habit Quest nào</h3>
          <p>Tạo habit đầu tiên bằng cách gắn 1 app Windows (ví dụ <strong>FL64.exe</strong>, <strong>Code.exe</strong>) — mỗi khi bạn bật app đó lên, timer sẽ tự động chạy và lấp đầy lưới 30 ngày.</p>
          <button class="primary-btn" id="empty-create-btn">+ TẠO HABIT ĐẦU TIÊN</button>
        </div>
      `;
      const btn = document.getElementById('empty-create-btn');
      if (btn) btn.addEventListener('click', () => openHabitModal());
      return;
    }

    el.habitsGrid.innerHTML = habits
      .map((h) => {
        const basicSec = h.basic_goal_sec || 120;
        const fullSec = h.daily_goal_sec || 1800;
        const displayGoalSec = h.in_phase_1 && !h.in_bonus_stage ? basicSec : fullSec;
        const pct = Math.min(100, h.today_pct || 0);

        let stageBadgeHtml = '';
        let barExtraClass = '';
        if (h.today_full_done) {
          stageBadgeHtml = `<span class="stage-pill maxed">✦ MAX ${fmtCompact(fullSec)}</span>`;
          barExtraClass = 'is-maxed';
        } else if (h.in_bonus_stage) {
          stageBadgeHtml = `<span class="stage-pill bonus">✓ ${fmtCompact(basicSec)} DONE • BONUS → ${fmtCompact(fullSec)}</span>`;
          barExtraClass = 'is-bonus';
        } else if (h.in_phase_1) {
          stageBadgeHtml = `<span class="stage-pill">DAY ${h.cycle_day_today}/14 • BASE ${fmtCompact(basicSec)}</span>`;
        } else {
          stageBadgeHtml = `<span class="stage-pill">PHASE 2 • GOAL ${fmtCompact(fullSec)}</span>`;
        }

        const daysHtml = h.days
          .map((d) => {
            const cls = [
              'day-sq',
              d.completed ? 'completed' : '',
              d.full_completed ? 'full-maxed' : '',
              d.phase === 2 ? 'phase-2' : 'phase-1',
              d.is_today ? 'is-today' : '',
              d.is_milestone_14 ? 'milestone-14' : '',
            ]
              .filter(Boolean)
              .join(' ');
            const phaseNote =
              d.phase === 1
                ? `Giai đoạn 1 (Cơ bản ${fmtCompact(basicSec)} / Bonus ${fmtCompact(fullSec)})`
                : `Giai đoạn 2 (Mục tiêu ${fmtCompact(fullSec)})`;
            const milestoneTip = d.is_milestone_14
              ? ' • ★ MỐC THIẾT LẬP THÓI QUEN (DAY 14)'
              : '';
            const maxNote = d.full_completed ? ' • ✦ Đạt MAX!' : '';
            const title = `Day ${d.day_num} (${d.date_str})${milestoneTip}\n${phaseNote}\nĐã làm: ${fmtCompact(d.seconds)} / ${fmtCompact(d.goal_sec)} (${Math.round(d.pct)}%)${maxNote}`;
            const fillHtml =
              !d.completed && d.pct > 0
                ? `<div class="day-sq-fill" style="height:${Math.max(12, d.pct)}%"></div>`
                : '';
            const sparkHtml =
              d.full_completed && !d.is_milestone_14
                ? `<span class="max-spark">✦</span>`
                : '';
            const inner = d.is_milestone_14
              ? `<span class="m14-star">★</span><span class="day-sq-num">14</span>`
              : `<span class="day-sq-num">${d.day_num}</span>`;
            return `<div class="${cls}" title="${escapeHtml(title)}">${fillHtml}${sparkHtml}${inner}</div>`;
          })
          .join('');

        return `
          <article class="habit-card ${h.is_running ? 'is-running' : ''} ${h.habit_formed ? 'is-formed' : ''}" style="--h-color:${escapeHtml(h.color)}">
            <div class="habit-top">
              <div class="habit-identity">
                <div class="habit-icon-box">${escapeHtml(h.icon)}</div>
                <div class="habit-title-wrap">
                  <div class="habit-name-row">
                    <h3 class="habit-name">${escapeHtml(h.name)}</h3>
                    ${h.habit_formed ? '<span class="formed-badge">★ HABIT FORMED</span>' : ''}
                  </div>
                  <div class="habit-meta">
                    <span class="proc-tag">${escapeHtml(h.process_name)}</span>
                    ${
                      state.selectedDeviceId === 'all' && (state.devices || []).length > 1
                        ? `<span class="dev-tag ${h.platform === 'android' ? 'android' : ''}">${platformIcon(h.platform)} ${escapeHtml(h.device_name || h.platform)}</span>`
                        : ''
                    }
                    ${
                      h.is_local_device !== false
                        ? `<button type="button" class="mode-toggle-btn ${h.track_mode === 'focus' ? 'focus-mode' : ''}" data-toggle-mode="${h.id}" title="Bấm để đổi chế độ: OPEN APP (chạy khi app đang bật) ↔ FOCUS ONLY (chỉ chạy khi focus cửa sổ)">
                            ${h.track_mode === 'focus' ? 'FOCUS ONLY' : 'OPEN APP'}
                          </button>`
                        : ''
                    }
                    ${
                      h.is_running
                        ? `<span class="live-running-tag timer-digits">● RUNNING +${fmtHMS(h.live_session_sec || 0)}</span>`
                        : ''
                    }
                    <span>${h.completed_days}/30 ngày</span>
                  </div>
                </div>
              </div>

              <div class="habit-actions">
                ${
                  h.is_local_device !== false
                    ? `<button class="launch-btn" data-launch="${h.id}" title="Mở app ${escapeHtml(h.process_name)} và bắt đầu timer">▶ LAUNCH</button>`
                    : ''
                }
                <button class="mini-btn" data-edit="${h.id}" title="Chỉnh sửa habit">✎</button>
                <button class="mini-btn danger" data-delete="${h.id}" title="Xóa habit">✕</button>
              </div>
            </div>

            <div class="quest-progress-box">
              <div class="quest-stats-row">
                <div class="quest-timer timer-digits">
                  <span>${fmtHMS(h.today_sec)} <span class="goal-dim">/ ${fmtHMS(displayGoalSec)}</span></span>
                  ${stageBadgeHtml}
                </div>
                <div class="quest-badges timer-digits">
                  <span class="quest-pct">${Math.round(pct)}%</span>
                  <span class="quest-streak">🔥 ${h.streak}d</span>
                  <span class="quest-lvl">LVL ${h.level}</span>
                </div>
              </div>
              <div class="game-bar-track">
                <div class="game-bar-fill ${barExtraClass}" style="width:${pct}%"></div>
                <div class="game-bar-segments"></div>
              </div>
            </div>

            <div class="matrix-wrap">
              <div class="matrix-header">
                <span>DAY 1–14: ${fmtCompact(basicSec)} BASE &nbsp;|&nbsp; DAY 15–30: ${fmtCompact(fullSec)} GOAL</span>
                <span class="matrix-milestone-note">★ DAY 14 = HABIT FORMED</span>
              </div>
              <div class="matrix-grid">
                ${daysHtml}
              </div>
            </div>
          </article>
        `;
      })
      .join('');
  }

  function renderUsageList() {
    const items = filterBySelectedDevice(state.today_usage || []);
    el.usageDateChip.textContent = state.today_str || 'TODAY';

    if (items.length === 0) {
      el.usageList.innerHTML = `<div class="empty-inline">Chưa có dữ liệu app hôm nay cho thiết bị đang chọn.</div>`;
      return;
    }

    const maxSec = Math.max(1, ...items.map((x) => x.total_sec || 0));
    const habitKeys = new Set(
      state.habits.map((h) => `${h.device_id || ''}:${h.process_name.toLowerCase()}`)
    );
    const showDevTag = state.selectedDeviceId === 'all' && (state.devices || []).length > 1;

    el.usageList.innerHTML = items
      .map((item) => {
        const pct = Math.max(3, Math.min(100, (item.total_sec / maxSec) * 100));
        const hasHabit = habitKeys.has(`${item.device_id || ''}:${item.process_name.toLowerCase()}`);
        const isLocal = !item.device_id || item.device_id === state.local_device_id;
        const displayLabel =
          item.platform === 'android' && item.sample_title
            ? `${item.sample_title}`
            : item.process_name;
        return `
          <div class="usage-row">
            <div class="usage-top">
              <div class="usage-name">
                <span>${escapeHtml(displayLabel)}</span>
                ${
                  showDevTag
                    ? `<span class="dev-tag ${item.platform === 'android' ? 'android' : ''}">${platformIcon(item.platform)} ${escapeHtml(item.device_name || item.platform)}</span>`
                    : ''
                }
              </div>
              <div class="usage-right">
                <span class="usage-time timer-digits">${fmtCompact(item.total_sec)}</span>
                ${
                  hasHabit
                    ? `<span class="panel-chip">HABIT</span>`
                    : isLocal
                    ? `<button class="quick-habit-btn" data-quick-proc="${escapeHtml(item.process_name)}" data-quick-exe="${escapeHtml(item.exe_path || '')}">+ Habit</button>`
                    : ''
                }
              </div>
            </div>
            <div class="usage-bar-track">
              <div class="usage-bar-fill" style="width:${pct}%"></div>
            </div>
          </div>
        `;
      })
      .join('');
  }

  function updateSessionAppFilterOptions() {
    const currentVal = el.sessionAppFilter.value;
    const apps = new Set();
    (state.today_usage || []).forEach((u) => apps.add(u.process_name));
    (state.sessions || []).forEach((s) => apps.add(s.process_name));
    const sorted = Array.from(apps).sort((a, b) => a.localeCompare(b));

    const optionsHtml =
      `<option value="">All Apps</option>` +
      sorted.map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(a)}</option>`).join('');

    if (el.sessionAppFilter.innerHTML !== optionsHtml) {
      el.sessionAppFilter.innerHTML = optionsHtml;
      el.sessionAppFilter.value = currentVal;
    }
  }

  function renderSessions() {
    updateSessionAppFilterOptions();
    const rawList =
      state.sessionTab === 'habit'
        ? state.habit_sessions || []
        : state.sessions || [];
    const list = filterBySelectedDevice(rawList);
    const filterApp = state.filterApp.toLowerCase();
    const filtered = filterApp
      ? list.filter((s) => s.process_name.toLowerCase() === filterApp)
      : list;
    const showDevTag = state.selectedDeviceId === 'all' && (state.devices || []).length > 1;

    if (filtered.length === 0) {
      el.sessionList.innerHTML = `<div class="empty-inline">${
        state.sessionTab === 'habit'
          ? 'Chưa có Habit Session nào trong ngày này. Mở app đã gắn Habit để timer tự ghi nhận!'
          : 'Không có session nào trong ngày này.'
      }</div>`;
      return;
    }

    el.sessionList.innerHTML = filtered
      .map((s) => {
        const isActive = s.end_reason === 'active';
        const rawReason = (s.end_reason || 'ended').toLowerCase();
        const reasonLabel = isActive
          ? 'LIVE'
          : rawReason === 'app_closed'
          ? 'CLOSED'
          : rawReason.toUpperCase();
        const reasonClass = `reason-${rawReason}`;
        const label =
          state.sessionTab === 'habit' && s.habit_name
            ? `${s.habit_icon || '⚡'} ${s.habit_name} (${s.process_name})`
            : s.process_name;
        return `
          <div class="session-row ${isActive ? 'is-active' : ''}">
            <div class="session-times timer-digits">
              <span>▶ ${fmtClock(s.start_ts)}</span>
              <span class="t-end">${isActive ? '● Running...' : `■ ${fmtClock(s.end_ts)}`}</span>
            </div>
            <div class="session-main">
              <div class="session-proc">
                ${escapeHtml(label)}
                ${
                  showDevTag
                    ? `<span class="dev-tag ${s.platform === 'android' ? 'android' : ''}" style="margin-left:6px;">${platformIcon(s.platform)} ${escapeHtml(s.device_name || s.platform)}</span>`
                    : ''
                }
              </div>
              <div class="session-title" title="${escapeHtml(s.window_title)}">${escapeHtml(s.window_title || '—')}</div>
            </div>
            <div class="session-meta-right">
              <span class="session-dur timer-digits">${fmtCompact(s.duration_sec)}</span>
              <span class="reason-pill ${reasonClass}">${reasonLabel}</span>
            </div>
          </div>
        `;
      })
      .join('');
  }

  function renderSettings() {
    el.idleSelect.value = String(state.settings.idle_threshold_sec || 180);
    el.soundIcon.textContent = state.settings.sound_enabled ? '🔊' : '🔇';
    if (document.activeElement !== el.updateFeedInput && state.settings.update_feed_url !== undefined) {
      el.updateFeedInput.value = state.settings.update_feed_url || '';
    }
  }

  function renderSystem() {
    const sys = state.system;
    if (!sys) return;

    el.startupToggle.classList.toggle('active-on', Boolean(sys.autostart));
    el.startupToggle.title = sys.autostart
      ? 'Đang BẬT tự khởi động cùng Windows (bấm để tắt)'
      : 'Đang TẮT tự khởi động cùng Windows (bấm để bật)';

    const upd = sys.update || {};
    const curVer = sys.version || '1.0.0';
    el.updCurrentVer.textContent = `v${curVer}`;
    el.sysDataDir.textContent = sys.data_dir || '%LOCALAPPDATA%\\HabitPulse';

    const isAvail = upd.status === 'available';
    const isBusy = ['downloading', 'verifying', 'installing'].includes(upd.status);

    el.updateBtn.classList.toggle('has-update', isAvail || isBusy);
    el.updateBtnText.textContent = isAvail
      ? `⬆ UPDATE v${upd.latest_version}`
      : isBusy
      ? `⬇ ${upd.progress_pct || 0}%`
      : `v${curVer}`;

    if (isAvail) {
      el.updateBanner.classList.remove('hidden');
      el.updateBannerText.textContent = `Có phiên bản mới v${upd.latest_version} (hiện tại v${curVer}) — Ấn để xem chi tiết & xác nhận cập nhật.`;
    } else {
      el.updateBanner.classList.add('hidden');
    }

    // Update modal content if visible or populated
    el.updLatestVer.textContent = upd.latest_version ? `v${upd.latest_version}` : '—';
    el.updateStatusBox.className = 'update-status-box';
    el.updateNotesBox.classList.add('hidden');
    el.btnConfirmUpdate.classList.add('hidden');
    el.updateProgressWrap.classList.add('hidden');

    if (upd.status === 'checking') {
      el.updateStatusMsg.textContent = 'Đang kiểm tra phiên bản mới từ máy chủ...';
    } else if (upd.status === 'available') {
      el.updateStatusBox.classList.add('available');
      el.updateStatusMsg.textContent = `Phát hiện phiên bản mới v${upd.latest_version}! Ấn "XÁC NHẬN CẬP NHẬT NGAY" để tải và cài đặt.`;
      if (upd.release_notes) {
        el.updateNotesBox.textContent = upd.release_notes;
        el.updateNotesBox.classList.remove('hidden');
      }
      el.btnConfirmUpdate.classList.remove('hidden');
      el.btnConfirmUpdate.disabled = false;
    } else if (upd.status === 'up_to_date') {
      el.updateStatusBox.classList.add('ok');
      el.updateStatusMsg.textContent = `Bạn đang dùng phiên bản mới nhất (v${curVer}).`;
    } else if (upd.status === 'downloading') {
      el.updateStatusBox.classList.add('available');
      el.updateStatusMsg.textContent = `Đang tải bản cập nhật v${upd.latest_version}...`;
      el.updateProgressWrap.classList.remove('hidden');
      const mbDone = ((upd.downloaded_bytes || 0) / (1024 * 1024)).toFixed(1);
      const mbTot = upd.total_bytes ? ` / ${(upd.total_bytes / (1024 * 1024)).toFixed(1)} MB` : ' MB';
      el.updateProgressLabel.textContent = `ĐANG TẢI (${mbDone}${mbTot})`;
      el.updateProgressPct.textContent = `${upd.progress_pct || 0}%`;
      el.updateProgressFill.style.width = `${upd.progress_pct || 0}%`;
    } else if (upd.status === 'verifying') {
      el.updateStatusBox.classList.add('available');
      el.updateStatusMsg.textContent = 'Đang xác thực toàn vẹn gói cài đặt (SHA-256)...';
      el.updateProgressWrap.classList.remove('hidden');
      el.updateProgressLabel.textContent = 'ĐANG KIỂM TRA FILE...';
      el.updateProgressPct.textContent = '100%';
      el.updateProgressFill.style.width = '100%';
    } else if (upd.status === 'installing') {
      el.updateStatusBox.classList.add('ok');
      el.updateStatusMsg.textContent = 'Đang cài đặt phiên bản mới — ứng dụng sẽ tự động khởi động lại sau vài giây!';
      el.updateProgressWrap.classList.remove('hidden');
      el.updateProgressLabel.textContent = 'ĐANG CÀI ĐẶT & KHỞI ĐỘNG LẠI...';
      el.updateProgressPct.textContent = '100%';
      el.updateProgressFill.style.width = '100%';
    } else if (upd.status === 'error') {
      el.updateStatusBox.classList.add('err');
      el.updateStatusMsg.textContent = upd.error || 'Không kiểm tra được cập nhật.';
    } else {
      el.updateStatusMsg.innerHTML =
        'Nhập nguồn cập nhật (GitHub <code>user/repo</code> hoặc URL <code>manifest.json</code>) rồi bấm <strong>KIỂM TRA</strong>.';
    }
  }

  function applyStatePayload(payload, fromFilter = false) {
    if (payload.today_str) {
      state.today_str = payload.today_str;
      if (!state.filterDate) {
        state.filterDate = payload.today_str;
        el.sessionDateFilter.value = payload.today_str;
      }
    }
    if (payload.settings) {
      state.settings = payload.settings;
      renderSettings();
    }
    if (payload.system) {
      state.system = payload.system;
      renderSystem();
    }
    if (payload.local_device_id) state.local_device_id = payload.local_device_id;
    if (payload.devices) state.devices = payload.devices;
    if (payload.live) state.live = payload.live;
    if (payload.player) state.player = payload.player;
    if (payload.habits) {
      state.habits = payload.habits;
      checkCelebrations();
    }
    if (payload.today_usage) state.today_usage = payload.today_usage;

    // Only overwrite sessions from stream when viewing today's date
    if (payload.habit_sessions && (fromFilter || state.filterDate === state.today_str)) {
      state.habit_sessions = payload.habit_sessions;
    }
    if (payload.sessions && (fromFilter || state.filterDate === state.today_str)) {
      state.sessions = payload.sessions;
    }

    state.lastMessageAt = Date.now();
    renderDeviceBar();
    renderSyncModal();
    renderPlayerHUD();
    renderLiveRadar();
    renderHabits();
    renderUsageList();
    renderSessions();
  }

  // ---------- API ACTIONS ----------
  async function fetchFullState() {
    const res = await fetch('/api/state', { cache: 'no-store' });
    if (res.ok) {
      const data = await res.json();
      applyStatePayload(data, true);
    }
  }

  async function fetchFilteredSessions() {
    const d = state.filterDate || state.today_str;
    const url = `/api/sessions?date=${encodeURIComponent(d)}`;
    const res = await fetch(url, { cache: 'no-store' });
    if (res.ok) {
      const data = await res.json();
      state.habit_sessions = data.habit_sessions || [];
      state.sessions = data.sessions || [];
      renderSessions();
    }
  }

  async function toggleHabitMode(habitId) {
    const h = state.habits.find((x) => x.id === habitId);
    if (!h) return;
    const nextMode = h.track_mode === 'focus' ? 'open' : 'focus';
    const res = await fetch(`/api/habits/${habitId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ track_mode: nextMode }),
    });
    if (res.ok) {
      const data = await res.json();
      if (data.state) applyStatePayload(data.state, true);
      showToast(
        nextMode === 'open'
          ? `Đã chuyển "${h.name}" sang OPEN APP (cứ mở app là chạy timer)`
          : `Đã chuyển "${h.name}" sang FOCUS ONLY (chỉ chạy khi đang bấm cửa sổ)`
      );
    }
  }

  async function updateSettings(patch) {
    const res = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    if (res.ok) {
      const data = await res.json();
      state.settings = data.settings;
      renderSettings();
    }
  }

  async function launchHabitApp(habitId) {
    const res = await fetch(`/api/habits/${habitId}/launch`, { method: 'POST' });
    const data = await res.json();
    if (res.ok && data.ok) {
      playEngageSound();
      showToast(`🚀 ${data.message} — Timer sẽ tự chạy khi cửa sổ hiện lên!`);
    } else {
      showToast(`⚠ ${data.message || 'Không mở được app. Hãy kiểm tra đường dẫn .exe'}`, 'gold');
    }
  }

  async function deleteHabit(habitId) {
    const habit = state.habits.find((h) => h.id === habitId);
    if (!confirm(`Xóa habit "${habit ? habit.name : ''}"? (Lịch sử session vẫn được giữ lại)`)) {
      return;
    }
    const res = await fetch(`/api/habits/${habitId}`, { method: 'DELETE' });
    if (res.ok) {
      const data = await res.json();
      if (data.state) applyStatePayload(data.state, true);
      showToast('Đã xóa habit');
    }
  }

  // ---------- MODAL LOGIC ----------
  async function loadAppPicker() {
    el.appPickerChips.innerHTML = `<span class="picker-loading">Đang quét app trên Windows...</span>`;
    try {
      const res = await fetch('/api/apps');
      const data = await res.json();
      const apps = data.apps || [];
      if (apps.length === 0) {
        el.appPickerChips.innerHTML = `<span class="picker-loading">Chưa phát hiện app nào — hãy nhập tên .exe bên dưới</span>`;
        return;
      }
      el.appPickerChips.innerHTML = apps
        .map(
          (a) => `
          <button type="button" class="app-chip"
            data-proc="${escapeHtml(a.process_name)}"
            data-exe="${escapeHtml(a.exe_path || '')}"
            title="${escapeHtml(a.sample_title || a.exe_path || a.process_name)}">
            ${a.is_running ? '<span class="run-dot"></span>' : ''}
            <span>${escapeHtml(a.process_name)}</span>
          </button>
        `
        )
        .join('');
    } catch (_) {
      el.appPickerChips.innerHTML = `<span class="picker-loading">Không tải được danh sách app</span>`;
    }
  }

  function setPickerVisuals(icon, color) {
    selectedIcon = icon || '🎵';
    selectedColor = color || '#10F5A0';
    el.iconPicker.querySelectorAll('.pick-item').forEach((b) => {
      b.classList.toggle('active', b.dataset.icon === selectedIcon);
    });
    el.colorPicker.querySelectorAll('.color-swatch').forEach((b) => {
      b.classList.toggle('active', b.dataset.color.toLowerCase() === selectedColor.toLowerCase());
    });
  }

  function openHabitModal(prefill = null) {
    el.habitForm.reset();
    el.habitId.value = '';
    el.habitStartDate.value = state.today_str || new Date().toISOString().slice(0, 10);
    el.habitBasicGoal.value = '2';
    el.habitGoal.value = '30';
    el.habitTrackMode.value = 'open';
    setPickerVisuals('🎵', '#10F5A0');

    if (prefill && prefill.id) {
      el.modalTitle.textContent = 'EDIT HABIT QUEST';
      el.habitId.value = String(prefill.id);
      el.habitName.value = prefill.name || '';
      el.habitProcess.value = prefill.process_name || '';
      el.habitExePath.value = prefill.exe_path || '';
      el.habitBasicGoal.value = String(Math.max(1, Math.round((prefill.basic_goal_sec || 120) / 60)));
      el.habitGoal.value = String(Math.max(1, Math.round((prefill.daily_goal_sec || 1800) / 60)));
      el.habitStartDate.value = prefill.start_date || el.habitStartDate.value;
      el.habitTrackMode.value = prefill.track_mode || 'open';
      setPickerVisuals(prefill.icon, prefill.color);
    } else if (prefill && prefill.process_name) {
      el.modalTitle.textContent = 'CREATE NEW HABIT QUEST';
      el.habitProcess.value = prefill.process_name;
      el.habitExePath.value = prefill.exe_path || '';
      el.habitName.value = prettyAppName(prefill.process_name);
    } else {
      el.modalTitle.textContent = 'CREATE NEW HABIT QUEST';
    }

    el.modal.classList.remove('hidden');
    loadAppPicker();
    setTimeout(() => el.habitName.focus(), 50);
  }

  function closeHabitModal() {
    el.modal.classList.add('hidden');
  }

  // ---------- EVENT LISTENERS ----------
  el.btnNewHabit.addEventListener('click', () => openHabitModal());
  el.modalClose.addEventListener('click', closeHabitModal);
  el.modalCancel.addEventListener('click', closeHabitModal);
  el.modal.addEventListener('click', (e) => {
    if (e.target === el.modal) closeHabitModal();
  });

  el.appPickerChips.addEventListener('click', (e) => {
    const chip = e.target.closest('.app-chip');
    if (!chip) return;
    el.habitProcess.value = chip.dataset.proc || '';
    el.habitExePath.value = chip.dataset.exe || '';
    if (!el.habitName.value.trim()) {
      el.habitName.value = prettyAppName(chip.dataset.proc || '');
    }
  });

  el.iconPicker.addEventListener('click', (e) => {
    const btn = e.target.closest('.pick-item');
    if (!btn) return;
    setPickerVisuals(btn.dataset.icon, selectedColor);
  });

  el.colorPicker.addEventListener('click', (e) => {
    const btn = e.target.closest('.color-swatch');
    if (!btn) return;
    setPickerVisuals(selectedIcon, btn.dataset.color);
  });

  el.habitForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const id = el.habitId.value.trim();
    const payload = {
      name: el.habitName.value.trim(),
      process_name: el.habitProcess.value.trim(),
      exe_path: el.habitExePath.value.trim(),
      basic_goal_min: parseInt(el.habitBasicGoal.value, 10) || 2,
      daily_goal_min: parseInt(el.habitGoal.value, 10) || 30,
      start_date: el.habitStartDate.value,
      track_mode: el.habitTrackMode.value || 'open',
      icon: selectedIcon,
      color: selectedColor,
    };

    const url = id ? `/api/habits/${id}` : '/api/habits';
    const method = id ? 'PUT' : 'POST';
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });

    if (res.ok) {
      const data = await res.json();
      if (data.state) applyStatePayload(data.state, true);
      closeHabitModal();
      playEngageSound();
      showToast(id ? 'Đã cập nhật Habit Quest!' : `⚡ Đã tạo Habit Quest "${payload.name}"!`);
    } else {
      const err = await res.json().catch(() => ({}));
      showToast(`⚠ ${err.error || 'Không thể lưu habit'}`, 'gold');
    }
  });

  el.habitsGrid.addEventListener('click', (e) => {
    const modeBtn = e.target.closest('[data-toggle-mode]');
    if (modeBtn) {
      toggleHabitMode(Number(modeBtn.dataset.toggleMode));
      return;
    }
    const launchBtn = e.target.closest('[data-launch]');
    if (launchBtn) {
      launchHabitApp(Number(launchBtn.dataset.launch));
      return;
    }
    const editBtn = e.target.closest('[data-edit]');
    if (editBtn) {
      const h = state.habits.find((x) => x.id === Number(editBtn.dataset.edit));
      if (h) openHabitModal(h);
      return;
    }
    const delBtn = e.target.closest('[data-delete]');
    if (delBtn) {
      deleteHabit(Number(delBtn.dataset.delete));
    }
  });

  el.sessionTabs.addEventListener('click', (e) => {
    const tabBtn = e.target.closest('[data-tab]');
    if (!tabBtn) return;
    state.sessionTab = tabBtn.dataset.tab;
    el.sessionTabs.querySelectorAll('.seg-tab').forEach((b) => {
      b.classList.toggle('active', b.dataset.tab === state.sessionTab);
    });
    renderSessions();
  });

  el.usageList.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-quick-proc]');
    if (!btn) return;
    openHabitModal({
      process_name: btn.dataset.quickProc,
      exe_path: btn.dataset.quickExe,
    });
  });

  el.idleSelect.addEventListener('change', () => {
    const val = parseInt(el.idleSelect.value, 10);
    updateSettings({ idle_threshold_sec: val });
    showToast(`Đã đặt Idle Auto-End = ${val >= 60 ? `${val / 60} phút` : `${val}s`}`);
  });

  el.soundToggle.addEventListener('click', () => {
    const next = !state.settings.sound_enabled;
    updateSettings({ sound_enabled: next });
    if (next) playEngageSound();
  });

  el.sessionDateFilter.addEventListener('change', () => {
    state.filterDate = el.sessionDateFilter.value;
    fetchFilteredSessions();
  });

  el.sessionAppFilter.addEventListener('change', () => {
    state.filterApp = el.sessionAppFilter.value;
    renderSessions();
  });

  async function toggleStartup() {
    const next = !(state.system && state.system.autostart);
    const res = await fetch('/api/startup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: next }),
    });
    const data = await res.json();
    if (res.ok && data.ok) {
      if (state.system) state.system.autostart = data.autostart;
      renderSystem();
      showToast(data.message || (data.autostart ? 'Đã bật tự chạy cùng Windows' : 'Đã tắt tự chạy cùng Windows'));
    } else {
      showToast(`⚠ ${data.message || 'Lỗi cấu hình Startup'}`, 'gold');
    }
  }

  let updatePollTimer = null;
  function startUpdateStatusPolling() {
    if (updatePollTimer) return;
    updatePollTimer = setInterval(async () => {
      try {
        const res = await fetch('/api/update/status', { cache: 'no-store' });
        if (!res.ok) return;
        const upd = await res.json();
        if (state.system) state.system.update = upd;
        renderSystem();
        if (!['checking', 'downloading', 'verifying', 'installing'].includes(upd.status)) {
          clearInterval(updatePollTimer);
          updatePollTimer = null;
        }
      } catch (_) {}
    }, 450);
  }

  async function checkForUpdates() {
    const feedUrl = el.updateFeedInput.value.trim();
    el.btnCheckUpdate.disabled = true;
    if (state.system && state.system.update) {
      state.system.update.status = 'checking';
      renderSystem();
    }
    try {
      const res = await fetch('/api/update/check', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ feed_url: feedUrl }),
      });
      const upd = await res.json();
      if (state.system) state.system.update = upd;
      state.settings.update_feed_url = feedUrl;
      renderSystem();
      if (upd.status === 'available') {
        playEngageSound();
        showToast(`⬆ Có bản mới v${upd.latest_version}! Ấn Xác nhận để cập nhật.`, 'gold');
      } else if (upd.status === 'up_to_date') {
        showToast(`✓ Đang dùng bản mới nhất (v${upd.current_version})`);
      }
    } finally {
      el.btnCheckUpdate.disabled = false;
    }
  }

  async function confirmInstallUpdate() {
    el.btnConfirmUpdate.disabled = true;
    const res = await fetch('/api/update/install', { method: 'POST' });
    const data = await res.json();
    if (res.ok && data.ok) {
      if (state.system && data.update) state.system.update = data.update;
      renderSystem();
      startUpdateStatusPolling();
      showToast('⬇ Đang tải & cài đặt bản cập nhật mới...', 'gold');
    } else {
      el.btnConfirmUpdate.disabled = false;
      showToast(`⚠ ${data.message || 'Không thể bắt đầu cập nhật'}`, 'gold');
    }
  }

  function openUpdateModal(autoCheck = false) {
    el.updateModal.classList.remove('hidden');
    if (state.settings.update_feed_url !== undefined) {
      el.updateFeedInput.value = state.settings.update_feed_url || '';
    }
    renderSystem();
    if (autoCheck && el.updateFeedInput.value.trim()) {
      checkForUpdates();
    }
  }

  function closeUpdateModal() {
    el.updateModal.classList.add('hidden');
  }

  window.openUpdateModal = openUpdateModal;

  function openSyncModal() {
    renderSyncModal();
    el.syncModal.classList.remove('hidden');
  }

  function closeSyncModal() {
    el.syncModal.classList.add('hidden');
  }

  el.devicePills.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-device-id]');
    if (!btn) return;
    state.selectedDeviceId = btn.dataset.deviceId || 'all';
    renderDeviceBar();
    renderHabits();
    renderUsageList();
    renderSessions();
  });

  el.syncBtn.addEventListener('click', openSyncModal);
  el.deviceBarSyncBtn.addEventListener('click', openSyncModal);
  el.syncModalClose.addEventListener('click', closeSyncModal);
  el.syncModalDone.addEventListener('click', closeSyncModal);
  el.syncModal.addEventListener('click', (e) => {
    if (e.target === el.syncModal) closeSyncModal();
  });
  el.syncModeTabs.addEventListener('click', (e) => {
    const tab = e.target.closest('[data-smode]');
    if (!tab) return;
    const mode = tab.dataset.smode;
    el.syncModeTabs.querySelectorAll('.seg-tab').forEach((b) => {
      b.classList.toggle('active', b.dataset.smode === mode);
    });
    el.syncPaneSyncthing.classList.toggle('hidden', mode !== 'syncthing');
    el.syncPaneCloud.classList.toggle('hidden', mode !== 'cloud');
    el.syncPaneLan.classList.toggle('hidden', mode !== 'lan');
  });

  el.btnBrowseSyncthing.addEventListener('click', async () => {
    el.btnBrowseSyncthing.disabled = true;
    try {
      const res = await fetch('/api/sync/browse-folder', { method: 'POST', body: '{}' });
      const data = await res.json();
      if (data.ok && data.folder) {
        el.syncthingDirInput.value = data.folder;
        if (data.state) applyStatePayload(data.state, true);
        showToast(`📁 ${data.result ? data.result.message : 'Đã chọn thư mục Syncthing!'}`);
      }
    } finally {
      el.btnBrowseSyncthing.disabled = false;
    }
  });

  el.btnRunFolderSync.addEventListener('click', async () => {
    el.btnRunFolderSync.disabled = true;
    try {
      const res = await fetch('/api/sync/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode: 'folder',
          syncthing_dir: el.syncthingDirInput.value.trim(),
        }),
      });
      const data = await res.json();
      if (data.state) applyStatePayload(data.state, true);
      const r = data.result || {};
      showToast(r.ok ? `✓ ${r.message}` : `⚠ ${r.message || 'Lỗi Syncthing'}`, r.ok ? '' : 'gold');
    } finally {
      el.btnRunFolderSync.disabled = false;
    }
  });

  el.btnRunCloudSync.addEventListener('click', async () => {
    el.btnRunCloudSync.disabled = true;
    try {
      const res = await fetch('/api/sync/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode: 'cloud',
          cloud_sync_url: el.cloudUrlInput.value.trim(),
          cloud_sync_pin: el.cloudPinInput.value.trim(),
        }),
      });
      const data = await res.json();
      if (data.state) applyStatePayload(data.state, true);
      const r = data.result || {};
      showToast(r.ok ? `☁️ ${r.message}` : `⚠ ${r.message || 'Lỗi Cloud Sync'}`, r.ok ? '' : 'gold');
    } finally {
      el.btnRunCloudSync.disabled = false;
    }
  });

  el.btnCopySyncUrl.addEventListener('click', async () => {
    const url = el.syncHubUrl.textContent.trim();
    try {
      await navigator.clipboard.writeText(url);
      showToast(`📋 Đã copy Hub URL: ${url}`);
    } catch (_) {
      showToast(`Hub URL: ${url}`);
    }
  });
  el.btnRegenPin.addEventListener('click', async () => {
    const res = await fetch('/api/sync/pin', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    if (res.ok) {
      const data = await res.json();
      if (state.system && data.sync) state.system.sync = data.sync;
      renderSyncModal();
      showToast(`🔐 Đã tạo mã PIN Sync mới: ${data.sync.sync_pin}`);
    }
  });

  el.startupToggle.addEventListener('click', toggleStartup);
  el.updateBtn.addEventListener('click', () => openUpdateModal(false));
  el.bannerOpenUpdate.addEventListener('click', () => openUpdateModal(false));
  el.updateModalClose.addEventListener('click', closeUpdateModal);
  el.updateModalLater.addEventListener('click', closeUpdateModal);
  el.updateModal.addEventListener('click', (e) => {
    if (e.target === el.updateModal) closeUpdateModal();
  });
  el.btnCheckUpdate.addEventListener('click', checkForUpdates);
  el.btnConfirmUpdate.addEventListener('click', confirmInstallUpdate);

  // ---------- SSE STREAM + WATCHDOG ----------
  function connectStream() {
    const es = new EventSource('/api/stream');
    es.onmessage = (evt) => {
      try {
        const data = JSON.parse(evt.data);
        applyStatePayload(data, false);
      } catch (_) {}
    };
    es.onerror = () => {
      es.close();
      el.liveStatusText.textContent = 'RECONNECTING...';
      setTimeout(connectStream, 2000);
    };
  }

  // Fallback watchdog: if SSE is quiet > 2.5s for any reason, poll /api/state
  setInterval(() => {
    if (Date.now() - state.lastMessageAt > 2500) {
      fetchFullState().catch(() => {});
    }
  }, 2000);

  // Boot
  fetchFullState().then(connectStream);
})();

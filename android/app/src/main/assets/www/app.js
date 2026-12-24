(() => {
  'use strict';

  const hasBridge = typeof window.AndroidBridge !== 'undefined';

  const state = {
    data: null,
    selectedDeviceId: 'all',
    activeView: 'habits',
    sessionSubTab: 'all',
    installedApps: [],
    selectedIcon: '📱',
    selectedColor: '#10F5A0',
  };

  const el = {
    syncStatusLine: document.getElementById('sync-status-line'),
    permCard: document.getElementById('perm-card'),
    btnGrantUsage: document.getElementById('btn-grant-usage'),
    playerLevel: document.getElementById('player-level'),
    playerXpText: document.getElementById('player-xp-text'),
    playerXpFill: document.getElementById('player-xp-fill'),
    todayTotalTime: document.getElementById('today-total-time'),

    devicesCountNote: document.getElementById('devices-count-note'),
    devicePills: document.getElementById('device-pills'),
    mainTabs: document.getElementById('main-tabs'),
    tabHabitsCnt: document.getElementById('tab-habits-cnt'),

    viewHabits: document.getElementById('view-habits'),
    viewUsage: document.getElementById('view-usage'),
    viewSessions: document.getElementById('view-sessions'),
    habitsList: document.getElementById('habits-list'),
    usageList: document.getElementById('usage-list'),
    sessionsList: document.getElementById('sessions-list'),
    sessionSubTabs: document.getElementById('session-sub-tabs'),

    btnSyncModal: document.getElementById('btn-sync-modal'),
    btnUpdateModal: document.getElementById('btn-update-modal'),
    updateBanner: document.getElementById('update-banner'),
    updateBannerText: document.getElementById('update-banner-text'),
    btnBannerUpdate: document.getElementById('btn-banner-update'),

    syncModal: document.getElementById('sync-modal'),
    syncClose: document.getElementById('sync-close'),
    syncModeTabs: document.getElementById('sync-mode-tabs'),
    syncPaneSyncthing: document.getElementById('sync-pane-syncthing'),
    syncPaneServer: document.getElementById('sync-pane-server'),
    syncthingFolderLabel: document.getElementById('syncthing-folder-label'),
    btnPickSyncthing: document.getElementById('btn-pick-syncthing'),
    btnSyncFolderNow: document.getElementById('btn-sync-folder-now'),
    syncUrlInput: document.getElementById('sync-url-input'),
    syncPinInput: document.getElementById('sync-pin-input'),
    syncDevnameInput: document.getElementById('sync-devname-input'),
    syncFeedbackBox: document.getElementById('sync-feedback-box'),
    btnSyncSaveOnly: document.getElementById('btn-sync-save-only'),
    btnSyncNow: document.getElementById('btn-sync-now'),

    updateModal: document.getElementById('update-modal'),
    updateClose: document.getElementById('update-close'),
    updateLater: document.getElementById('update-later'),
    updCurVer: document.getElementById('upd-cur-ver'),
    updLatestVer: document.getElementById('upd-latest-ver'),
    updateFeedInput: document.getElementById('update-feed-input'),
    btnCheckUpdate: document.getElementById('btn-check-update'),
    updStatusBox: document.getElementById('upd-status-box'),
    updNotes: document.getElementById('upd-notes'),
    updProgressWrap: document.getElementById('upd-progress-wrap'),
    updProgressLabel: document.getElementById('upd-progress-label'),
    updProgressPct: document.getElementById('upd-progress-pct'),
    updProgressFill: document.getElementById('upd-progress-fill'),
    btnConfirmUpdate: document.getElementById('btn-confirm-update'),

    btnNewHabit: document.getElementById('btn-new-habit'),
    habitModal: document.getElementById('habit-modal'),
    habitModalTitle: document.getElementById('habit-modal-title'),
    habitClose: document.getElementById('habit-close'),
    habitCancel: document.getElementById('habit-cancel'),
    habitForm: document.getElementById('habit-form'),
    habitId: document.getElementById('habit-id'),
    appSearch: document.getElementById('app-search'),
    appChips: document.getElementById('app-chips'),
    habitName: document.getElementById('habit-name'),
    habitPkg: document.getElementById('habit-pkg'),
    habitBasicMin: document.getElementById('habit-basic-min'),
    habitFullMin: document.getElementById('habit-full-min'),
    habitStartDate: document.getElementById('habit-start-date'),
    iconPicker: document.getElementById('icon-picker'),
    colorPicker: document.getElementById('color-picker'),

    toastBox: document.getElementById('toast-box'),
  };

  function pad2(n) { return String(Math.floor(n)).padStart(2, '0'); }

  function fmtCompact(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    if (s < 60) return `${s}s`;
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (h > 0) return `${h}h ${m}m`;
    return `${m}m`;
  }

  function fmtHMS(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    return `${pad2(s / 3600)}:${pad2((s % 3600) / 60)}:${pad2(s % 60)}`;
  }

  function fmtClock(ts) {
    if (!ts) return '--:--';
    const d = new Date(ts * 1000);
    return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  }

  function esc(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function showToast(msg) {
    const node = document.createElement('div');
    node.className = 'toast';
    node.textContent = msg;
    el.toastBox.appendChild(node);
    setTimeout(() => node.remove(), 3000);
  }

  function platformIcon(p) {
    return (p || '').toLowerCase() === 'android' ? '📱' : '💻';
  }

  function filterByDevice(items) {
    if (!items) return [];
    if (state.selectedDeviceId === 'all') return items;
    return items.filter((x) => x.device_id === state.selectedDeviceId);
  }

  function renderAll() {
    const d = state.data;
    if (!d) return;

    // Permission card
    el.permCard.classList.toggle('hidden', Boolean(d.has_usage_permission));

    // Sync subtitle
    const sync = d.sync || {};
    if (sync.last_sync_ts) {
      el.syncStatusLine.textContent = `SYNCED ${fmtClock(sync.last_sync_ts)} • ${(d.devices || []).length} DEVICES`;
    } else {
      el.syncStatusLine.textContent = `OFFLINE • ${d.local_device_name || 'ANDROID'}`;
    }

    // Player HUD
    const p = d.player || {};
    el.playerLevel.textContent = p.level || 1;
    el.playerXpText.textContent = `${(p.level_xp || 0).toLocaleString()} / ${(p.level_xp_max || 1000).toLocaleString()} XP`;
    el.playerXpFill.style.width = `${Math.min(100, ((p.level_xp || 0) / (p.level_xp_max || 1000)) * 100)}%`;

    const devs = d.devices || [];
    let displayTodaySec = p.today_total_sec || 0;
    if (state.selectedDeviceId !== 'all') {
      const selDev = devs.find((x) => x.device_id === state.selectedDeviceId);
      displayTodaySec = selDev ? selDev.today_total_sec || 0 : 0;
    }
    el.todayTotalTime.textContent = fmtCompact(displayTodaySec);

    renderDevices(devs);
    renderHabits();
    renderUsage();
    renderSessions();
    if (d.update) renderUpdateUi(d.update);
    if (d.sync && el.syncthingFolderLabel) {
      el.syncthingFolderLabel.textContent = d.sync.syncthing_label || (d.sync.syncthing_uri ? 'Đã kết nối thư mục' : 'Chưa chọn thư mục');
    }
  }

  function renderUpdateUi(upd) {
    if (!upd) return;
    const cur = upd.current_version || '1.2.0';
    el.updCurVer.textContent = `v${cur}`;
    el.updLatestVer.textContent = upd.latest_version ? `v${upd.latest_version}` : '—';
    if (document.activeElement !== el.updateFeedInput && upd.feed_url !== undefined) {
      el.updateFeedInput.value = upd.feed_url || '';
    }

    const isAvail = upd.status === 'available';
    const isBusy = ['downloading', 'verifying'].includes(upd.status);
    el.btnUpdateModal.classList.toggle('has-upd', isAvail || isBusy);
    el.btnUpdateModal.textContent = isAvail
      ? `⬆ v${upd.latest_version}`
      : isBusy
      ? `⬇ ${upd.progress_pct || 0}%`
      : `v${cur}`;

    if (isAvail) {
      el.updateBanner.classList.remove('hidden');
      el.updateBannerText.textContent = `⬆ Có bản mới v${upd.latest_version} (hiện tại v${cur})`;
    } else {
      el.updateBanner.classList.add('hidden');
    }

    el.updStatusBox.className = 'feedback-box';
    el.updNotes.classList.add('hidden');
    el.btnConfirmUpdate.classList.add('hidden');
    el.updProgressWrap.classList.add('hidden');

    if (upd.status === 'checking') {
      el.updStatusBox.textContent = 'Đang kiểm tra phiên bản mới...';
    } else if (upd.status === 'available') {
      el.updStatusBox.classList.add('ok');
      el.updStatusBox.textContent = `Có phiên bản mới v${upd.latest_version}! Ấn "XÁC NHẬN CẬP NHẬT NGAY" để tải & cài đặt APK.`;
      if (upd.release_notes) {
        el.updNotes.textContent = upd.release_notes;
        el.updNotes.classList.remove('hidden');
      }
      el.btnConfirmUpdate.classList.remove('hidden');
      el.btnConfirmUpdate.disabled = false;
    } else if (upd.status === 'up_to_date') {
      el.updStatusBox.classList.add('ok');
      el.updStatusBox.textContent = `Bạn đang dùng bản mới nhất (v${cur}).`;
    } else if (upd.status === 'downloading') {
      el.updStatusBox.textContent = `Đang tải file APK v${upd.latest_version}...`;
      el.updProgressWrap.classList.remove('hidden');
      const mb = ((upd.downloaded_bytes || 0) / (1024 * 1024)).toFixed(1);
      const tot = upd.total_bytes ? ` / ${(upd.total_bytes / (1024 * 1024)).toFixed(1)} MB` : ' MB';
      el.updProgressLabel.textContent = `ĐANG TẢI (${mb}${tot})`;
      el.updProgressPct.textContent = `${upd.progress_pct || 0}%`;
      el.updProgressFill.style.width = `${upd.progress_pct || 0}%`;
    } else if (upd.status === 'verifying') {
      el.updStatusBox.textContent = 'Đang kiểm tra toàn vẹn file APK (SHA-256)...';
      el.updProgressWrap.classList.remove('hidden');
      el.updProgressLabel.textContent = 'ĐANG XÁC THỰC...';
      el.updProgressPct.textContent = '100%';
      el.updProgressFill.style.width = '100%';
    } else if (upd.status === 'ready_to_install') {
      el.updStatusBox.classList.add('ok');
      el.updStatusBox.textContent = 'Đã tải xong APK! Hãy bấm Cài đặt trên hộp thoại hệ thống Android (nếu Android hỏi cấp quyền cài nguồn này, gạt bật 1 lần rồi quay lại).';
    } else if (upd.status === 'error') {
      el.updStatusBox.classList.add('err');
      el.updStatusBox.textContent = upd.error || 'Lỗi kiểm tra cập nhật.';
    } else {
      el.updStatusBox.innerHTML = 'Nhập GitHub repo (<code>user/repo</code>) hoặc URL <code>manifest-android.json</code> rồi bấm <strong>KIỂM TRA</strong>.';
    }
  }

  function renderDevices(devs) {
    el.devicesCountNote.textContent = `${devs.length} thiết bị`;
    const totalAll = devs.reduce((a, b) => a + (b.today_total_sec || 0), 0);

    const allHtml = `
      <button type="button" class="dev-pill ${state.selectedDeviceId === 'all' ? 'active' : ''}" data-dev="all">
        <span>🌐 TẤT CẢ</span>
        <span class="t-mini digits">${fmtCompact(totalAll)}</span>
      </button>
    `;

    const listHtml = devs
      .map((dev) => {
        const active = state.selectedDeviceId === dev.device_id;
        const label = dev.is_local ? `${dev.device_name} (MÁY NÀY)` : dev.device_name;
        return `
          <button type="button" class="dev-pill ${active ? 'active' : ''}" data-dev="${esc(dev.device_id)}">
            <span class="dot ${dev.is_online ? 'on' : ''}"></span>
            <span>${platformIcon(dev.platform)} ${esc(label)}</span>
            <span class="t-mini digits">${fmtCompact(dev.today_total_sec)}</span>
          </button>
        `;
      })
      .join('');

    el.devicePills.innerHTML = allHtml + listHtml;
  }

  function renderHabits() {
    const d = state.data;
    const habits = filterByDevice(d.habits || []);
    el.tabHabitsCnt.textContent = habits.length;
    const showDevTag = state.selectedDeviceId === 'all' && (d.devices || []).length > 1;

    if (habits.length === 0) {
      el.habitsList.innerHTML = `
        <div class="empty-box">
          Chưa có Habit nào cho thiết bị đang chọn.<br/>
          Bấm <strong>+ HABIT</strong> để gắn 1 app Android, hoặc bấm <strong>🔄 SYNC</strong> để kéo các Habit từ Windows PC (như FL Studio) sang điện thoại!
        </div>
      `;
      return;
    }

    el.habitsList.innerHTML = habits
      .map((h) => {
        const basicSec = h.basic_goal_sec || 120;
        const fullSec = h.daily_goal_sec || 1800;
        const displayGoal = h.in_phase_1 && !h.in_bonus_stage ? basicSec : fullSec;
        const pct = Math.min(100, h.today_pct || 0);

        let stageHtml = '';
        let barCls = '';
        if (h.today_full_done) {
          stageHtml = `<span class="stage-tag max">✦ MAX ${fmtCompact(fullSec)}</span>`;
          barCls = 'max';
        } else if (h.in_bonus_stage) {
          stageHtml = `<span class="stage-tag bonus">✓ ${fmtCompact(basicSec)} • BONUS → ${fmtCompact(fullSec)}</span>`;
        } else if (h.in_phase_1) {
          stageHtml = `<span class="stage-tag">DAY ${h.cycle_day_today}/14 • BASE ${fmtCompact(basicSec)}</span>`;
        } else {
          stageHtml = `<span class="stage-tag">PHASE 2 • ${fmtCompact(fullSec)}</span>`;
        }

        const gridHtml = (h.days || [])
          .map((day) => {
            const cls = [
              'sq',
              day.completed ? 'done' : '',
              day.full_completed ? 'max' : '',
              day.phase === 2 ? 'p2' : '',
              day.is_today ? 'today' : '',
              day.is_milestone_14 ? 'm14' : '',
            ]
              .filter(Boolean)
              .join(' ');
            const fill = !day.completed && day.pct > 0
              ? `<div class="sq-fill" style="height:${Math.max(12, day.pct)}%"></div>`
              : '';
            const inner = day.is_milestone_14
              ? `<span>★</span><span>14</span>`
              : `<span>${day.day_num}</span>`;
            return `<div class="${cls}">${fill}${inner}</div>`;
          })
          .join('');

        return `
          <article class="habit-card ${h.habit_formed ? 'is-formed' : ''}" style="--h-color:${esc(h.color || '#10F5A0')}">
            <div class="habit-head">
              <div class="habit-left">
                <div class="h-icon">${esc(h.icon || '⚡')}</div>
                <div>
                  <div class="h-name">${esc(h.name)} ${h.habit_formed ? '★' : ''}</div>
                  <div class="h-meta">
                    <span class="tag-sm">${esc(h.process_name)}</span>
                    ${
                      showDevTag
                        ? `<span class="tag-sm tag-dev ${h.platform === 'android' ? 'and' : ''}">${platformIcon(h.platform)} ${esc(h.device_name || h.platform)}</span>`
                        : ''
                    }
                    <span>${h.completed_days || 0}/30d • 🔥${h.streak || 0}</span>
                  </div>
                </div>
              </div>
              ${
                h.is_local_device
                  ? `<div class="h-actions">
                      <button type="button" class="launch-sm" data-launch="${esc(h.process_name)}">▶ MỞ</button>
                      <button type="button" class="mini-ic" data-edit="${h.id}">✎</button>
                      <button type="button" class="mini-ic" data-del="${h.id}">✕</button>
                    </div>`
                  : `<span class="tag-sm tag-dev">${platformIcon(h.platform)} REMOTE</span>`
              }
            </div>

            <div>
              <div class="bar-row digits">
                <span>${fmtHMS(h.today_sec)} <span class="bar-sub">/ ${fmtHMS(displayGoal)}</span></span>
                ${stageHtml}
              </div>
              <div class="g-track">
                <div class="g-fill ${barCls}" style="width:${pct}%"></div>
              </div>
            </div>

            <div>
              <div class="m-head">
                <span>DAY 1–14: ${fmtCompact(basicSec)} | DAY 15–30: ${fmtCompact(fullSec)}</span>
                <span style="color:var(--gold)">★ DAY 14</span>
              </div>
              <div class="m-grid">${gridHtml}</div>
            </div>
          </article>
        `;
      })
      .join('');
  }

  function renderUsage() {
    const d = state.data;
    const list = filterByDevice(d.today_usage || []).slice().sort((a, b) => (b.total_sec || 0) - (a.total_sec || 0));
    const showDevTag = state.selectedDeviceId === 'all' && (d.devices || []).length > 1;

    if (list.length === 0) {
      el.usageList.innerHTML = `<div class="empty-box">Chưa có dữ liệu ứng dụng hôm nay cho thiết bị đang chọn.</div>`;
      return;
    }

    const maxSec = Math.max(1, ...list.map((x) => x.total_sec || 0));
    const localHabits = new Set(
      (d.habits || [])
        .filter((h) => h.is_local_device)
        .map((h) => h.process_name.toLowerCase())
    );

    el.usageList.innerHTML = list
      .map((u) => {
        const pct = Math.max(3, Math.min(100, ((u.total_sec || 0) / maxSec) * 100));
        const isLocal = u.device_id === d.local_device_id;
        const alreadyHabit = isLocal && localHabits.has((u.process_name || '').toLowerCase());
        const displayName = u.platform === 'android' && u.sample_title ? u.sample_title : u.process_name;

        return `
          <div class="item-card">
            <div class="item-top">
              <div class="item-name">
                <span>${esc(displayName)}</span>
                ${
                  showDevTag
                    ? `<span class="tag-sm tag-dev ${u.platform === 'android' ? 'and' : ''}">${platformIcon(u.platform)} ${esc(u.device_name || u.platform)}</span>`
                    : ''
                }
              </div>
              <div class="item-right">
                <span class="u-time digits">${fmtCompact(u.total_sec)}</span>
                ${
                  isLocal && !alreadyHabit
                    ? `<button type="button" class="q-btn" data-qpkg="${esc(u.process_name)}" data-qname="${esc(displayName)}">+ Habit</button>`
                    : ''
                }
              </div>
            </div>
            <div class="u-track"><div class="u-fill" style="width:${pct}%"></div></div>
          </div>
        `;
      })
      .join('');
  }

  function renderSessions() {
    const d = state.data;
    const raw = state.sessionSubTab === 'habit' ? d.habit_sessions || [] : d.sessions || [];
    const list = filterByDevice(raw).slice().sort((a, b) => (b.start_ts || 0) - (a.start_ts || 0));
    const showDevTag = state.selectedDeviceId === 'all' && (d.devices || []).length > 1;

    if (list.length === 0) {
      el.sessionsList.innerHTML = `<div class="empty-box">Chưa có session nào hôm nay.</div>`;
      return;
    }

    el.sessionsList.innerHTML = list
      .slice(0, 80)
      .map((s) => {
        const reason = (s.end_reason || 'switched').toLowerCase();
        const title = s.habit_name
          ? `${s.habit_icon || '⚡'} ${s.habit_name}`
          : s.platform === 'android' && s.window_title
          ? s.window_title
          : s.process_name;
        return `
          <div class="item-card">
            <div class="sess-row">
              <div class="sess-left">
                <div class="sess-time digits">▶ ${fmtClock(s.start_ts)} → ${reason === 'active' ? 'LIVE' : fmtClock(s.end_ts)}</div>
                <div class="sess-title">
                  ${esc(title)}
                  ${
                    showDevTag
                      ? `<span class="tag-sm tag-dev ${s.platform === 'android' ? 'and' : ''}" style="margin-left:5px;">${platformIcon(s.platform)} ${esc(s.device_name || '')}</span>`
                      : ''
                  }
                </div>
                <div class="sess-sub">${esc(s.process_name)}${s.window_title && s.window_title !== title ? ' • ' + esc(s.window_title) : ''}</div>
              </div>
              <div class="sess-right">
                <div class="u-time digits">${fmtCompact(s.duration_sec)}</div>
                <span class="reason ${reason}">${reason === 'active' ? 'LIVE' : reason.toUpperCase()}</span>
              </div>
            </div>
          </div>
        `;
      })
      .join('');
  }

  // ---------- APP PICKER ----------
  function loadInstalledApps() {
    if (!hasBridge) return;
    try {
      state.installedApps = JSON.parse(window.AndroidBridge.getInstalledApps() || '[]');
    } catch (_) {
      state.installedApps = [];
    }
    renderAppChips('');
  }

  function renderAppChips(query) {
    const q = (query || '').trim().toLowerCase();
    const matched = state.installedApps
      .filter((a) => !q || a.app_label.toLowerCase().includes(q) || a.package_name.toLowerCase().includes(q))
      .slice(0, 24);
    if (matched.length === 0) {
      el.appChips.innerHTML = `<span style="font-size:0.74rem;color:var(--text-2);">Không tìm thấy app khớp</span>`;
      return;
    }
    el.appChips.innerHTML = matched
      .map(
        (a) => `<button type="button" class="app-chip" data-pkg="${esc(a.package_name)}" data-label="${esc(a.app_label)}">${esc(a.app_label)}</button>`
      )
      .join('');
  }

  function setPickers(icon, color) {
    state.selectedIcon = icon || '📱';
    state.selectedColor = color || '#10F5A0';
    el.iconPicker.querySelectorAll('.pick-btn').forEach((b) => b.classList.toggle('active', b.dataset.icon === state.selectedIcon));
    el.colorPicker.querySelectorAll('.swatch').forEach((b) => b.classList.toggle('active', b.dataset.color === state.selectedColor));
  }

  function openHabitModal(prefill = null) {
    el.habitForm.reset();
    el.habitId.value = '';
    el.habitBasicMin.value = '2';
    el.habitFullMin.value = '30';
    el.habitStartDate.value = (state.data && state.data.today_str) || new Date().toISOString().slice(0, 10);
    setPickers('📱', '#10F5A0');

    if (prefill && prefill.id) {
      el.habitModalTitle.textContent = 'SỬA HABIT ANDROID';
      el.habitId.value = String(prefill.id);
      el.habitName.value = prefill.name || '';
      el.habitPkg.value = prefill.process_name || '';
      el.habitBasicMin.value = String(Math.max(1, Math.round((prefill.basic_goal_sec || 120) / 60)));
      el.habitFullMin.value = String(Math.max(1, Math.round((prefill.daily_goal_sec || 1800) / 60)));
      el.habitStartDate.value = prefill.start_date || el.habitStartDate.value;
      setPickers(prefill.icon, prefill.color);
    } else if (prefill && prefill.package_name) {
      el.habitModalTitle.textContent = 'TẠO HABIT ANDROID';
      el.habitPkg.value = prefill.package_name;
      el.habitName.value = prefill.app_label || prefill.package_name;
    } else {
      el.habitModalTitle.textContent = 'TẠO HABIT ANDROID';
    }

    el.habitModal.classList.remove('hidden');
    loadInstalledApps();
  }

  function openSyncModal() {
    const sync = (state.data && state.data.sync) || {};
    el.syncUrlInput.value = sync.hub_url || '';
    el.syncPinInput.value = sync.sync_pin || '';
    el.syncDevnameInput.value = (state.data && state.data.local_device_name) || '';
    el.syncthingFolderLabel.textContent = sync.syncthing_label || (sync.syncthing_uri ? 'Đã kết nối thư mục' : 'Chưa chọn thư mục');
    el.syncFeedbackBox.className = 'feedback-box';
    if (sync.status === 'error' && sync.error) {
      el.syncFeedbackBox.classList.add('err');
      el.syncFeedbackBox.textContent = sync.error;
    } else if (sync.status === 'ok' && sync.last_sync_ts) {
      el.syncFeedbackBox.classList.add('ok');
      el.syncFeedbackBox.textContent = `Đồng bộ gần nhất lúc ${fmtClock(sync.last_sync_ts)} thành công!`;
    }
    el.syncModal.classList.remove('hidden');
  }

  function openUpdateModal() {
    el.updateModal.classList.remove('hidden');
    if (state.data && state.data.update) renderUpdateUi(state.data.update);
  }

  // ---------- EVENTS ----------
  el.btnGrantUsage.addEventListener('click', () => {
    if (hasBridge) window.AndroidBridge.openUsageAccessSettings();
  });

  el.devicePills.addEventListener('click', (e) => {
    const pill = e.target.closest('[data-dev]');
    if (!pill) return;
    state.selectedDeviceId = pill.dataset.dev;
    renderAll();
  });

  el.mainTabs.addEventListener('click', (e) => {
    const tab = e.target.closest('[data-view]');
    if (!tab) return;
    state.activeView = tab.dataset.view;
    el.mainTabs.querySelectorAll('.main-tab').forEach((b) => b.classList.toggle('active', b.dataset.view === state.activeView));
    el.viewHabits.classList.toggle('hidden', state.activeView !== 'habits');
    el.viewUsage.classList.toggle('hidden', state.activeView !== 'usage');
    el.viewSessions.classList.toggle('hidden', state.activeView !== 'sessions');
  });

  el.sessionSubTabs.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-stab]');
    if (!btn) return;
    state.sessionSubTab = btn.dataset.stab;
    el.sessionSubTabs.querySelectorAll('.sub-tab').forEach((b) => b.classList.toggle('active', b.dataset.stab === state.sessionSubTab));
    renderSessions();
  });

  el.btnSyncModal.addEventListener('click', openSyncModal);
  el.syncClose.addEventListener('click', () => el.syncModal.classList.add('hidden'));

  el.syncModeTabs.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-smode]');
    if (!btn) return;
    const mode = btn.dataset.smode;
    el.syncModeTabs.querySelectorAll('.sub-tab').forEach((b) => b.classList.toggle('active', b.dataset.smode === mode));
    el.syncPaneSyncthing.classList.toggle('hidden', mode !== 'syncthing');
    el.syncPaneServer.classList.toggle('hidden', mode !== 'server');
  });

  el.btnPickSyncthing.addEventListener('click', () => {
    if (!hasBridge) return;
    window.AndroidBridge.saveSyncConfig(
      el.syncUrlInput.value.trim(),
      el.syncPinInput.value.trim(),
      el.syncDevnameInput.value.trim()
    );
    window.AndroidBridge.pickSyncthingFolder();
  });

  el.btnSyncFolderNow.addEventListener('click', () => {
    if (!hasBridge) return;
    window.AndroidBridge.saveSyncConfig(
      el.syncUrlInput.value.trim(),
      el.syncPinInput.value.trim(),
      el.syncDevnameInput.value.trim()
    );
    el.btnSyncFolderNow.disabled = true;
    el.btnSyncFolderNow.textContent = 'ĐANG SYNC...';
    window.AndroidBridge.syncNow('folder');
  });

  el.btnSyncSaveOnly.addEventListener('click', () => {
    if (!hasBridge) return;
    const raw = window.AndroidBridge.saveSyncConfig(
      el.syncUrlInput.value.trim(),
      el.syncPinInput.value.trim(),
      el.syncDevnameInput.value.trim()
    );
    state.data = JSON.parse(raw);
    renderAll();
    showToast('Đã lưu cấu hình Sync');
  });

  el.btnSyncNow.addEventListener('click', () => {
    if (!hasBridge) return;
    window.AndroidBridge.saveSyncConfig(
      el.syncUrlInput.value.trim(),
      el.syncPinInput.value.trim(),
      el.syncDevnameInput.value.trim()
    );
    el.btnSyncNow.disabled = true;
    el.btnSyncNow.textContent = 'ĐANG ĐỒNG BỘ...';
    el.syncFeedbackBox.className = 'feedback-box';
    el.syncFeedbackBox.textContent = 'Đang kết nối tới Cloud / Server & đồng bộ thiết bị...';
    window.AndroidBridge.syncNow('server');
  });

  el.btnUpdateModal.addEventListener('click', openUpdateModal);
  el.btnBannerUpdate.addEventListener('click', openUpdateModal);
  el.updateClose.addEventListener('click', () => el.updateModal.classList.add('hidden'));
  el.updateLater.addEventListener('click', () => el.updateModal.classList.add('hidden'));

  el.btnCheckUpdate.addEventListener('click', () => {
    if (!hasBridge) return;
    el.updStatusBox.className = 'feedback-box';
    el.updStatusBox.textContent = 'Đang kiểm tra phiên bản mới...';
    window.AndroidBridge.checkUpdate(el.updateFeedInput.value.trim());
  });

  el.btnConfirmUpdate.addEventListener('click', () => {
    if (!hasBridge) return;
    el.btnConfirmUpdate.disabled = true;
    window.AndroidBridge.confirmInstallUpdate();
  });

  el.btnNewHabit.addEventListener('click', () => openHabitModal());
  el.habitClose.addEventListener('click', () => el.habitModal.classList.add('hidden'));
  el.habitCancel.addEventListener('click', () => el.habitModal.classList.add('hidden'));
  el.appSearch.addEventListener('input', () => renderAppChips(el.appSearch.value));

  el.appChips.addEventListener('click', (e) => {
    const chip = e.target.closest('.app-chip');
    if (!chip) return;
    el.habitPkg.value = chip.dataset.pkg;
    if (!el.habitName.value.trim()) el.habitName.value = chip.dataset.label;
  });

  el.iconPicker.addEventListener('click', (e) => {
    const b = e.target.closest('.pick-btn');
    if (b) setPickers(b.dataset.icon, state.selectedColor);
  });

  el.colorPicker.addEventListener('click', (e) => {
    const b = e.target.closest('.swatch');
    if (b) setPickers(state.selectedIcon, b.dataset.color);
  });

  el.habitForm.addEventListener('submit', (e) => {
    e.preventDefault();
    if (!hasBridge) return;
    const payload = {
      name: el.habitName.value.trim(),
      process_name: el.habitPkg.value.trim(),
      basic_goal_min: parseInt(el.habitBasicMin.value, 10) || 2,
      daily_goal_min: parseInt(el.habitFullMin.value, 10) || 30,
      start_date: el.habitStartDate.value,
      icon: state.selectedIcon,
      color: state.selectedColor,
    };
    const id = el.habitId.value.trim();
    const resStr = id
      ? window.AndroidBridge.updateHabit(Number(id), JSON.stringify(payload))
      : window.AndroidBridge.createHabit(JSON.stringify(payload));
    const parsed = JSON.parse(resStr);
    if (parsed.error) {
      showToast(`⚠ ${parsed.error}`);
      return;
    }
    state.data = parsed;
    el.habitModal.classList.add('hidden');
    renderAll();
    showToast(id ? 'Đã cập nhật Habit!' : `⚡ Đã tạo Habit "${payload.name}"!`);
  });

  el.habitsList.addEventListener('click', (e) => {
    const launchBtn = e.target.closest('[data-launch]');
    if (launchBtn && hasBridge) {
      const r = JSON.parse(window.AndroidBridge.launchApp(launchBtn.dataset.launch));
      showToast(r.ok ? `🚀 ${r.message}` : `⚠ ${r.message}`);
      return;
    }
    const editBtn = e.target.closest('[data-edit]');
    if (editBtn) {
      const h = (state.data.habits || []).find((x) => x.is_local_device && String(x.id) === editBtn.dataset.edit);
      if (h) openHabitModal(h);
      return;
    }
    const delBtn = e.target.closest('[data-del]');
    if (delBtn && hasBridge) {
      if (!confirm('Xóa Habit này?')) return;
      state.data = JSON.parse(window.AndroidBridge.deleteHabit(Number(delBtn.dataset.del)));
      renderAll();
      showToast('Đã xóa Habit');
    }
  });

  el.usageList.addEventListener('click', (e) => {
    const q = e.target.closest('[data-qpkg]');
    if (!q) return;
    openHabitModal({ package_name: q.dataset.qpkg, app_label: q.dataset.qname });
  });

  // ---------- BRIDGE CALLBACKS FROM KOTLIN ----------
  window.onAndroidState = (jsonStr) => {
    try {
      state.data = JSON.parse(jsonStr);
      renderAll();
    } catch (_) {}
  };

  window.onAndroidSyncDone = (resultStr) => {
    el.btnSyncNow.disabled = false;
    el.btnSyncNow.textContent = '☁️ ĐỒNG BỘ NGAY';
    el.btnSyncFolderNow.disabled = false;
    el.btnSyncFolderNow.textContent = '🔄 SYNC NGAY';
    try {
      const res = JSON.parse(resultStr);
      if (res.state) {
        state.data = res.state;
        renderAll();
      }
      el.syncFeedbackBox.className = `feedback-box ${res.ok ? 'ok' : 'err'}`;
      el.syncFeedbackBox.textContent = res.message || (res.ok ? 'Đồng bộ thành công!' : 'Lỗi đồng bộ');
      if (!res.silent) {
        showToast(res.ok ? `✓ ${res.message}` : `⚠ ${res.message}`);
      }
    } catch (_) {}
  };

  window.onAndroidUpdateStatus = (updStr) => {
    try {
      const upd = JSON.parse(updStr);
      if (state.data) state.data.update = upd;
      renderUpdateUi(upd);
      if (upd.status === 'available') {
        showToast(`⬆ Có bản Android mới v${upd.latest_version}!`);
      } else if (upd.status === 'up_to_date') {
        showToast(`✓ Đang dùng bản mới nhất (v${upd.current_version})`);
      }
    } catch (_) {}
  };

  // Boot
  if (hasBridge) {
    try {
      state.data = JSON.parse(window.AndroidBridge.getState());
      renderAll();
    } catch (_) {}
  }
})();

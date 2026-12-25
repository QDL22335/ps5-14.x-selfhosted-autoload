/*
 * ps5-14.x-selfhosted-autoload — ElNino 成功页上的 R2 注入入口（overlay）
 *
 * 逻辑：
 *   1. 轮询 #success-banner（ElNino 的 show_success() 把它从 hidden 变为显示）→ 判定越狱完成
 *   2. 拉 /payloads/list（服务器实时扫描 payloads/ 目录）
 *   3. 在页面顶层盖一张卡片：列出将按顺序注入的 payload，提示「按 R2 键开始注入」
 *   4. 监听手柄 R2（Gamepad API buttons[7]）：按下 → 顶层跳转到 HTTP 注入页
 *      http://manuals.playstation.net/document/en/ps5/inject.html#auto
 *      （HTTPS 页不能 fetch http://127.0.0.1:9021，注入页必须走 HTTP；顶层导航不受混合内容限制）
 *   5. 不设倒计时、不自动开始：不按 R2 就永远不会注入。
 */
(function () {
  'use strict';

  var successSeen = false;
  var listLoaded = false;
  var payloads = [];
  var navigating = false;
  var overlay = null;
  var wasR2Down = false;

  function $(id) { return document.getElementById(id); }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtSize(n) {
    if (n >= 1048576) return (n / 1048576).toFixed(2) + ' MB';
    if (n >= 1024) return (n / 1024).toFixed(1) + ' KB';
    return n + ' B';
  }

  function injectStyle() {
    if ($('autoload-style')) return;
    var st = document.createElement('style');
    st.id = 'autoload-style';
    st.textContent = [
      '#autoload-overlay{position:fixed;inset:0;z-index:2147483647;display:flex;',
      'align-items:center;justify-content:center;padding:24px;overflow:auto;',
      'background:rgba(4,10,18,.94);color:#d7e2ee;',
      'font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}',
      '#autoload-overlay .al-card{width:100%;max-width:760px;text-align:center}',
      '#autoload-overlay .al-badge{font-size:.78rem;letter-spacing:.22em;',
      'text-transform:uppercase;color:#7ee787;margin-bottom:.6rem}',
      '#autoload-overlay .al-title{font-size:2.3rem;margin:0 0 .4rem;font-weight:700}',
      '#autoload-overlay .al-list{list-style:none;padding:0;margin:1rem 0;text-align:left}',
      '#autoload-overlay .al-list-title{font-size:.9rem;color:#8fa3b8;text-align:left;',
      'margin:.9rem 0 .1rem;letter-spacing:.03em}',
      '#autoload-overlay .al-list li{display:flex;align-items:center;gap:.8rem;',
      'background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.09);',
      'border-radius:10px;padding:.65rem 1rem;margin:.45rem 0}',
      '#autoload-overlay .al-idx{flex:0 0 auto;width:1.6rem;height:1.6rem;',
      'border-radius:50%;background:#7ee787;color:#04131f;font-weight:700;',
      'display:flex;align-items:center;justify-content:center;font-size:.85rem}',
      '#autoload-overlay .al-name{flex:1 1 auto;font-family:ui-monospace,Menlo,Consolas,monospace;',
      'font-size:.98rem;word-break:break-all}',
      '#autoload-overlay .al-size{flex:0 0 auto;color:#8fa3b8;font-size:.85rem}',
      '#autoload-overlay .al-hint{font-size:1.45rem;font-weight:700;color:#ffd166;margin-top:1rem}',
      '#autoload-overlay .al-err{font-size:1.05rem;color:#ff8a8a;margin-top:1rem}',
      '#autoload-overlay .al-sub{font-size:1rem;color:#8fa3b8;margin-top:.5rem}',
      '#autoload-overlay .al-r2{display:inline-block;padding:.15rem .55rem;margin:0 .15rem;',
      'border:2px solid #7ee787;border-radius:6px;color:#7ee787;font-weight:700}',
      '#autoload-overlay .al-wait{color:#ffd166;font-weight:700}'
    ].join('');
    document.head.appendChild(st);
  }

  function buildOverlay() {
    if (overlay) return overlay;
    injectStyle();
    overlay = document.createElement('div');
    overlay.id = 'autoload-overlay';
    overlay.innerHTML =
      '<div class="al-card">' +
        '<div class="al-badge">ElNino &middot; jailbreak complete</div>' +
        '<h1 class="al-title">\u8D8A\u72F1\u5B8C\u6210</h1>' +
        '<div class="al-list-title" id="al-list-title" hidden>\u5373\u5C06\u6CE8\u5165\u7684 ELF\uFF08\u6309\u987A\u5E8F\uFF09\uFF1A</div>' +
        '<ul class="al-list" id="al-list" hidden></ul>' +
        '<div class="al-hint" id="al-hint">\u6B63\u5728\u8BFB\u53D6 payload \u5217\u8868\u2026</div>' +
        '<div class="al-sub" id="al-sub"></div>' +
      '</div>';
    document.body.appendChild(overlay);
    return overlay;
  }

  function setHint(html) { var e = $('al-hint'); if (e) e.innerHTML = html; }
  function setSub(html) { var e = $('al-sub'); if (e) e.innerHTML = html; }

  function renderList() {
    var ul = $('al-list');
    if (!ul) return;
    var html = '';
    for (var i = 0; i < payloads.length; i++) {
      html += '<li><span class="al-idx">' + (i + 1) + '</span>' +
              '<span class="al-name">' + esc(payloads[i].name) + '</span>' +
              '<span class="al-size">' + fmtSize(payloads[i].size) + '</span></li>';
    }
    ul.innerHTML = html;
    ul.hidden = payloads.length === 0;
    var t = $('al-list-title');
    if (t) t.hidden = payloads.length === 0;
  }

  function loadList() {
    var req;
    try {
      req = fetch('/payloads/list', { cache: 'no-store' });
    } catch (e) {
      showListError(e);
      return;
    }
    req.then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (data) {
      payloads = (data && data.payloads) || [];
      listLoaded = true;
      renderList();
      if (!payloads.length) {
        setHint('\u670D\u52A1\u5668 payloads \u6587\u4EF6\u5939\u4E3A\u7A7A');
        setSub('\u5F80\u670D\u52A1\u5668 payloads/ \u76EE\u5F55\u653E\u5165 .elf \u6587\u4EF6\u540E\u5237\u65B0\u672C\u9875\uFF08\u65E0\u9700\u91CD\u542F\u670D\u52A1\uFF09');
        return;
      }
      setHint('\u5C06\u6309\u987A\u5E8F\u6CE8\u5165 ' + payloads.length + ' \u4E2A payload');
      setSub('<span class="al-wait">\u23F3 \u6B63\u5728\u7B49\u5F85</span> \u6309 <span class="al-r2">R2</span> \u952E\u5F00\u59CB\u6CE8\u5165 &middot; \u4E0D\u6309 R2 \u4E0D\u4F1A\u6CE8\u5165\u4EFB\u4F55\u4E1C\u897F');
    }).catch(showListError);
  }

  function showListError(e) {
    setHint('<span class="al-err">\u8BFB\u53D6 payload \u5217\u8868\u5931\u8D25\uFF1A' + esc((e && e.message) || e) + '</span>');
    setSub('\u6B63\u5728\u91CD\u8BD5\u2026');
    setTimeout(function () { if (successSeen) loadList(); }, 2000);
  }

  function r2Down() {
    try {
      if (!navigator.getGamepads) return false;
      var pads = navigator.getGamepads();
      for (var i = 0; i < pads.length; i++) {
        var gp = pads[i];
        if (!gp || !gp.buttons) continue;
        var b = gp.buttons[7]; // standard mapping: 6=L2, 7=R2
        if (b && (b.pressed || b.value > 0.5)) return true;
      }
    } catch (e) { /* ignore */ }
    return false;
  }

  function goInject() {
    if (navigating) return;
    navigating = true;
    try {
      location.href = 'http://' + location.host + '/document/en/ps5/inject.html#auto';
    } catch (e) {
      navigating = false;
    }
  }

  // 轮询 R2（上升沿触发，按住不放不会重复触发）
  setInterval(function () {
    var down = r2Down();
    if (down && !wasR2Down && successSeen && listLoaded && payloads.length && !navigating) {
      goInject();
    }
    wasR2Down = down;
  }, 60);

  // 等 ElNino 的 show_success()：它把 #success-banner 的 hidden 去掉
  setInterval(function () {
    if (successSeen) return;
    var b = $('success-banner');
    if (b && b.hidden === false) {
      successSeen = true;
      buildOverlay();
      loadList();
    }
  }, 250);
})();

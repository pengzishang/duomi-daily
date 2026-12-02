/* 班级日报 · C 版单页。数据按天存放在 ./data/briefs/<date>.json，index.json 作目录；勾选只存本机 localStorage。 */
(function () {
  "use strict";

  // 每天一个文件：data/briefs/<date>.json，index.json 列出可用日期。
  // dayCache 存已取回的日文件；manifestDates 存「有哪些天」，用来画胶囊条小圆点。
  var dayCache = {};
  var manifestDates = {};
  var manifestReady = false;
  var today = shanghaiToday();
  var WD = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

  var elInput = document.getElementById("date-input");
  var elStrip = document.getElementById("strip");
  var elContent = document.getElementById("content");
  var elSide = document.getElementById("side");
  var elFoot = document.getElementById("foot");
  var elPrev = document.getElementById("prev-day");
  var elNext = document.getElementById("next-day");
  var elToday = document.getElementById("today-btn");

  function shanghaiToday() {
    try {
      var f = new Intl.DateTimeFormat("en-CA", {
        timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit"
      });
      var o = {};
      f.formatToParts(new Date()).forEach(function (p) { o[p.type] = p.value; });
      return o.year + "-" + o.month + "-" + o.day;
    } catch (e) {
      var d = new Date();
      return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
    }
  }
  function pad(n) { return String(n).padStart(2, "0"); }
  function shift(s, delta) {
    var p = s.split("-");
    var d = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2] + delta));
    return d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate());
  }
  function weekday(s) {
    var p = s.split("-");
    return WD[new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])).getUTCDay()];
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  /* 勾选：键 = cb:<date>:<id>，id 由内容哈希派生，列表重排不丢 */
  function ck(d, id) { return "cb:" + d + ":" + id; }
  function isOn(d, id) { try { return localStorage.getItem(ck(d, id)) === "1"; } catch (e) { return false; } }
  function setOn(d, id, on) {
    try { on ? localStorage.setItem(ck(d, id), "1") : localStorage.removeItem(ck(d, id)); } catch (e) {}
  }

  function params() { return new URLSearchParams((location.hash || "").replace(/^#\/?/, "")); }
  function currentDate() {
    var d = params().get("date");
    return /^\d{4}-\d{2}-\d{2}$/.test(d || "") ? d : today;
  }
  function goDate(d) { location.hash = "#date=" + d; }

  function dayOf(d) { return dayCache[d] || null; }
  function statusOf(d) {
    var x = dayCache[d];
    if (x) return x.status;
    // 还没取回这一天时，先用 manifest 判断「有没有」，避免把已存在的日子画成空
    return manifestDates[d] || "missing";
  }

  function loadDay(d) {
    if (dayCache[d] || !manifestDates[d]) return Promise.resolve(dayCache[d] || null);
    return fetch("./data/briefs/" + d + ".json", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (j) { dayCache[d] = j; return j; });
  }

  function countTodo(day) {
    var n = (day.tomorrow || []).length;
    (day.todo || []).forEach(function (s) { n += (s.items || []).length; });
    return n;
  }

  function renderStrip(cur) {
    var h = "";
    for (var i = -3; i <= 3; i++) {
      var d = shift(today, i);
      var has = statusOf(d) !== "missing";
      h += '<button type="button" class="strip-btn' + (d === cur ? " active" : "") +
        '" data-go="' + d + '"' + (d === cur ? ' aria-current="date"' : "") + '>' +
        '<span class="wd">' + (i === 0 ? "今天" : weekday(d).slice(1)) + "</span>" +
        '<span class="dd">' + d.slice(8) + "</span>" +
        (has ? '<span class="pip"></span>' : "") + "</button>";
    }
    elStrip.innerHTML = h;
  }

  function dayline(cur, day) {
    var bits = [cur, weekday(cur)];
    if (day && day.status === "full") {
      bits.push("待办 " + countTodo(day), "通知 " + (day.notices || []).length,
        "关注 " + (day.focus || []).length, "附件 " + (day.attachments || []).length);
    } else if (day && day.status === "attachments_only") {
      bits.push("仅附件 " + (day.attachments || []).length);
    } else if (day && day.status === "no_messages") {
      bits.push("当日无消息");
    } else {
      bits.push("无数据");
    }
    return '<p class="dayline"><b>' + esc(bits[0]) + "</b> · " + esc(bits.slice(1).join(" · ")) + "</p>";
  }

  function itemRow(d, it) {
    var on = isOn(d, it.id);
    return '<li class="item' + (on ? " done" : "") + '">' +
      '<input type="checkbox" id="' + esc(d + "-" + it.id) + '" data-date="' + esc(d) + '" data-id="' + esc(it.id) + '"' + (on ? " checked" : "") + ">" +
      '<label for="' + esc(d + "-" + it.id) + '">' + esc(it.text) + "</label></li>";
  }

  function todoSection(d, day) {
    var h = '<section class="section"><h2 class="sec-h">✅ 班级群 · TODO <span class="n">多米</span></h2>';
    if ((day.tomorrow || []).length) {
      h += '<div class="todo-card"><div class="sub-head">⏰ 明日事项</div><ul class="items">';
      day.tomorrow.forEach(function (it) { h += itemRow(d, it); });
      h += "</ul></div>";
    }
    (day.todo || []).forEach(function (s) {
      h += '<div class="todo-card"><div class="sub-head">' + esc(s.emoji || "") + " " + esc(s.subject) +
        "</div><ul class=\"items\">";
      (s.items || []).forEach(function (it) { h += itemRow(d, it); });
      h += "</ul></div>";
    });
    return h + "</section>";
  }

  function noticeSection(day) {
    if (!(day.notices || []).length) return "";
    var h = '<section class="section"><h2 class="sec-h">📌 近期通知 <span class="n">来自近 3 日</span></h2><ul class="timeline">';
    day.notices.forEach(function (n) {
      h += '<li><span class="src">' + esc(n.source || "—") + "</span><span>" + esc(n.text) + "</span></li>";
    });
    return h + "</ul></section>";
  }

  function focusSection(day) {
    if (!(day.focus || []).length) return "";
    var h = '<section class="section"><h2 class="sec-h">💡 家长群 · 关注</h2>';
    day.focus.forEach(function (f) {
      h += '<div class="focus-card"><span class="tag">待跟进</span>' + esc(f.text) +
        (f.source ? ' <span class="src">· ' + esc(f.source) + "</span>" : "") + "</div>";
    });
    return h + "</section>";
  }

  function sideSection(day) {
    var atts = (day && day.attachments) || [];
    var h = '<div class="side-card"><h3>📎 附件</h3>';
    if (!atts.length) {
      h += '<p class="empty-note">今日无附件</p>';
    } else {
      atts.forEach(function (a) {
        h += '<div class="att">' + esc(a.name) + ' <span class="type">[' + esc(a.type || "文件") + "]</span>" +
          (a.note ? '<div class="src">' + esc(a.note) + "</div>" : "") + "</div>";
      });
    }
    return h + "</div>";
  }

  function emptyBlock(big, sub, acts) {
    var h = '<div class="empty"><div class="big">' + esc(big) + '</div><div class="sub">' + esc(sub) + "</div>";
    if (acts.length) {
      h += '<div class="acts">';
      acts.forEach(function (a) { h += '<button type="button" data-go="' + a.to + '">' + esc(a.label) + "</button>"; });
      h += "</div>";
    }
    return h + "</div>";
  }

  function render() {
    var cur = currentDate();
    var day = dayOf(cur);
    var prev = shift(cur, -1);
    var next = shift(cur, 1);

    elInput.value = cur;
    elInput.max = today;
    elPrev.disabled = false;
    elNext.disabled = cur >= today;

    renderStrip(cur);

    var main = "";
    var foot = "";

    if (!day) {
      main = dayline(cur, null) + emptyBlock(
        cur + " 暂无数据",
        "该日没有班级群简报。老师作业通常下午发布，晚些可再看。",
        [{ label: "查看昨天", to: prev }, { label: "回到今天", to: today }]
      );
      foot = '<div>数据截至：—  ·  该日无记录</div>';
      elSide.innerHTML = sideSection(null);
    } else if (day.status === "no_messages") {
      main = dayline(cur, day) + emptyBlock(
        "当日无班级群消息",
        "已核实同步成功、时区与读表正常，两个群当天确实没有新消息。" + (day.note ? " " + day.note : ""),
        [{ label: "查看昨天", to: prev }].concat(cur === today ? [] : [{ label: "回到今天", to: today }])
      );
      foot = '<div>数据截至：' + esc(day.dataThrough || "—") + "  ·  当日无消息，已如实记录</div>";
      elSide.innerHTML = sideSection(day);
    } else if (day.status === "attachments_only") {
      main = dayline(cur, day) + emptyBlock(
        "仅附件 · 未生成简报",
        "该日只保存了附件，没有生成日报正文。",
        [{ label: "查看昨天", to: prev }]
      );
      foot = '<div>数据截至：' + esc(day.dataThrough || "—") + "</div>";
      elSide.innerHTML = sideSection(day);
    } else {
      main = dayline(cur, day) + todoSection(cur, day) + noticeSection(day) + focusSection(day);
      foot = '<div>已过滤：' + esc(day.filtered || "—") + "</div>" +
        '<div>数据截至：' + esc(day.dataThrough || "—") + "</div>" +
        "<div>勾选只保存在本机浏览器，不写回数据源</div>";
      elSide.innerHTML = sideSection(day);
    }

    elContent.innerHTML = main;
    elFoot.innerHTML = foot;
  }

  function fail(msg, detail) {
    elContent.innerHTML = emptyBlock("数据加载失败", msg,
      [{ label: "回到今天", to: today }]) +
      (detail ? '<p class="empty-note" style="margin-top:12px">' + esc(detail) + "</p>" : "");
    elFoot.innerHTML = "";
    elSide.innerHTML = "";
  }

  elInput.addEventListener("change", function () {
    if (!this.value) return;
    if (this.value > today) { this.value = today; return; }
    goDate(this.value);
  });
  elPrev.addEventListener("click", function () { goDate(shift(currentDate(), -1)); });
  elNext.addEventListener("click", function () {
    var n = shift(currentDate(), 1);
    if (n <= today) goDate(n);
  });
  elToday.addEventListener("click", function () { goDate(today); });

  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-go]");
    if (b) goDate(b.getAttribute("data-go"));
  });

  elContent.addEventListener("change", function (e) {
    var t = e.target;
    if (t.matches && t.matches('input[type="checkbox"]')) {
      var d = t.getAttribute("data-date");
      var id = t.getAttribute("data-id");
      var on = t.checked;
      setOn(d, id, on);
      var li = t.closest(".item");
      if (li) li.classList.toggle("done", on);
    }
  });

  function route() {
    var d = currentDate();
    loadDay(d).then(function () { render(); }).catch(function () { render(); });
  }
  window.addEventListener("hashchange", route);

  fetch("./data/briefs/index.json", { cache: "no-store" })
    .then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    })
    .then(function (j) {
      var list = (j && j.dates) || [];
      manifestDates = {};
      list.forEach(function (x) { if (x && x.date) manifestDates[x.date] = x.status || "full"; });
      manifestReady = true;
      return loadDay(currentDate());
    })
    .then(function () { render(); })
    .catch(function (err) {
      fail("无法读取 data/briefs/index.json。若从文件直接打开会触发浏览器同源限制，请用本地静态服务或线上地址访问。",
        String(err && err.message ? err.message : err));
    });
})();

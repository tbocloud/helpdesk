// TBO Support's website chat bubble (phase 36.5, docs/messages.md).
// One line on the website:
//   <script src="https://<TBO Support>/assets/helpdesk/js/tbo-chat.js" data-key="<key>" async></script>
// It talks only to TBO Support (helpdesk.api.website_chat). The visitor's id and secret token stay
// in this browser for 30 days after their last visit. Everything shown is written as text, never
// as HTML.
(function () {
  "use strict";
  var script = document.currentScript;
  if (!script || window.__tboChat) return;
  window.__tboChat = true;
  var key = script.getAttribute("data-key") || "";
  var hub = new URL(script.src).origin;
  var api = hub + "/api/method/helpdesk.api.website_chat.";
  var title = script.getAttribute("data-title") || "Team Back Office";
  var storeKey = "tbo-chat:" + key;
  var REMEMBER_MS = 30 * 24 * 3600 * 1000;
  var OPEN_EVERY = 4000;
  var CLOSED_EVERY = 30000;

  var state = load();
  var shown = {};
  var pending = [];
  var last = 0;
  var open = false;
  var backoff = 1;
  var timer = null;

  function load() {
    try {
      var saved = JSON.parse(localStorage.getItem(storeKey) || "null");
      if (saved && saved.visitor && Date.now() - saved.saved < REMEMBER_MS) {
        return saved;
      }
    } catch (e) {
      /* a browser without storage: the chat lasts this page */
    }
    return null;
  }

  function save(values) {
    state = values;
    if (state) state.saved = Date.now();
    try {
      if (state) localStorage.setItem(storeKey, JSON.stringify(state));
      else localStorage.removeItem(storeKey);
    } catch (e) {
      /* not kept: the chat lasts this page */
    }
  }

  function call(name, data) {
    return fetch(api + name, {
      method: "POST",
      headers: { "Content-Type": "text/plain;charset=UTF-8" },
      body: JSON.stringify(Object.assign({ key: key }, data)),
    }).then(read);
  }

  function read(response) {
    return response
      .json()
      .catch(function () {
        return {};
      })
      .then(function (data) {
        if (!response.ok) {
          var error = new Error(data.error || "The chat can't be reached.");
          error.status = response.status;
          throw error;
        }
        return data;
      });
  }

  // --- the page --------------------------------------------------------------------------------
  var host = document.createElement("div");
  host.style.cssText =
    "position:fixed;right:20px;bottom:20px;z-index:2147483000;";
  document.body.appendChild(host);
  var root = host.attachShadow ? host.attachShadow({ mode: "closed" }) : host;
  var style = document.createElement("style");
  style.textContent = [
    ":host{all:initial}",
    "*{box-sizing:border-box;font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}",
    ".launcher{width:56px;height:56px;border-radius:50%;border:0;background:#2563eb;color:#fff;cursor:pointer;box-shadow:0 6px 20px rgba(0,0,0,.25);display:flex;align-items:center;justify-content:center;position:relative}",
    ".launcher svg{width:26px;height:26px}",
    ".dot{position:absolute;top:4px;right:4px;width:12px;height:12px;border-radius:50%;background:#ef4444;border:2px solid #fff;display:none}",
    ".panel{position:absolute;right:0;bottom:72px;width:360px;height:520px;max-height:calc(100vh - 110px);background:#fff;border-radius:14px;box-shadow:0 12px 40px rgba(0,0,0,.28);display:none;flex-direction:column;overflow:hidden;color:#1f2937;font-size:14px}",
    ".panel.open{display:flex}",
    ".head{background:#2563eb;color:#fff;padding:14px 16px;display:flex;align-items:center;justify-content:space-between}",
    ".head b{font-size:15px}",
    ".close{background:transparent;border:0;color:#fff;font-size:22px;line-height:1;cursor:pointer}",
    ".list{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px;background:#f8fafc}",
    ".msg{max-width:80%;padding:8px 11px;border-radius:12px;white-space:pre-wrap;word-wrap:break-word;line-height:1.4}",
    ".msg.you{align-self:flex-end;background:#2563eb;color:#fff;border-bottom-right-radius:4px}",
    ".msg.us,.msg.ai,.msg.greet{align-self:flex-start;background:#fff;border:1px solid #e5e7eb;border-bottom-left-radius:4px}",
    ".msg.sending{opacity:.6}",
    ".who{display:block;font-size:11px;color:#6b7280;margin-bottom:2px}",
    ".msg a{color:inherit;text-decoration:underline;display:block;margin-top:4px}",
    ".msg img{max-width:100%;border-radius:8px;display:block;margin-top:4px}",
    ".foot{border-top:1px solid #e5e7eb;padding:8px;display:flex;gap:6px;align-items:flex-end}",
    ".foot textarea{flex:1;resize:none;border:1px solid #d1d5db;border-radius:8px;padding:8px;font-size:14px;max-height:120px;min-height:38px}",
    ".icon{background:transparent;border:0;cursor:pointer;color:#6b7280;padding:6px}",
    ".send{background:#2563eb;color:#fff;border:0;border-radius:8px;padding:9px 12px;cursor:pointer}",
    ".form{padding:16px;display:flex;flex-direction:column;gap:10px}",
    ".form input{border:1px solid #d1d5db;border-radius:8px;padding:9px;font-size:14px}",
    ".form .trap{position:absolute;left:-9999px;width:1px;height:1px;opacity:0}",
    ".note{font-size:12px;color:#b91c1c;padding:0 12px 8px}",
    "@media (max-width:480px){.panel{position:fixed;inset:0;width:auto;height:auto;max-height:none;border-radius:0}}",
  ].join("\n");
  root.appendChild(style);

  var launcher = el("button", "launcher");
  launcher.setAttribute("aria-label", "Chat with us");
  launcher.appendChild(icon());
  var dot = el("span", "dot");
  launcher.appendChild(dot);
  var panel = el("div", "panel");
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", title);
  root.appendChild(panel);
  root.appendChild(launcher);

  var head = el("div", "head");
  var heading = el("b");
  heading.textContent = title;
  var closer = el("button", "close");
  closer.setAttribute("aria-label", "Close");
  closer.textContent = "×";
  head.appendChild(heading);
  head.appendChild(closer);
  panel.appendChild(head);
  var body = el("div", "list");
  panel.appendChild(body);
  var note = el("div", "note");
  panel.appendChild(note);
  var footer = el("div");
  panel.appendChild(footer);

  function el(tag, cls) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    return node;
  }

  function icon() {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    var path = document.createElementNS(ns, "path");
    path.setAttribute(
      "d",
      "M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"
    );
    svg.appendChild(path);
    return svg;
  }

  function say(text) {
    note.textContent = text || "";
  }

  // --- before the chat: name and email -------------------------------------------------------------
  function showForm() {
    body.textContent = "";
    footer.textContent = "";
    footer.className = "";
    var form = el("form", "form");
    var intro = el("div", "msg greet");
    intro.textContent =
      "Hi! Tell us your name and email, then ask us anything.";
    var name = el("input");
    name.placeholder = "Your name";
    name.required = true;
    name.maxLength = 140;
    var email = el("input");
    email.type = "email";
    email.placeholder = "Your email";
    email.required = true;
    // the spam trap: hidden from people, filled in by robots
    var trap = el("input", "trap");
    trap.tabIndex = -1;
    trap.autocomplete = "off";
    trap.setAttribute("aria-hidden", "true");
    var go = el("button", "send");
    go.type = "submit";
    go.textContent = "Start the chat";
    form.appendChild(intro);
    form.appendChild(name);
    form.appendChild(email);
    form.appendChild(trap);
    form.appendChild(go);
    body.appendChild(form);
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      go.disabled = true;
      say("");
      call("start", {
        name: name.value,
        email: email.value,
        page: location.href,
        trap: trap.value,
      })
        .then(function (data) {
          if (!data.visitor) return;
          save({ visitor: data.visitor, token: data.token });
          showChat(data.greeting);
          poll(0);
        })
        .catch(function (error) {
          say(error.message);
        })
        .then(function () {
          go.disabled = false;
        });
    });
    name.focus();
  }

  // --- the chat ---------------------------------------------------------------------------------
  var input;
  function showChat(greeting) {
    body.textContent = "";
    shown = {};
    last = 0;
    if (greeting) {
      var hello = el("div", "msg greet");
      hello.textContent = greeting;
      body.appendChild(hello);
    }
    footer.textContent = "";
    footer.className = "foot";
    var file = el("input");
    file.type = "file";
    file.accept = "image/png,image/jpeg,image/gif,image/webp,application/pdf";
    file.style.display = "none";
    var attach = el("button", "icon");
    attach.setAttribute("aria-label", "Send a picture or PDF");
    attach.textContent = "📎";
    input = el("textarea");
    input.rows = 1;
    input.placeholder = "Write a message";
    input.maxLength = 4000;
    var go = el("button", "send");
    go.textContent = "Send";
    footer.appendChild(file);
    footer.appendChild(attach);
    footer.appendChild(input);
    footer.appendChild(go);
    attach.addEventListener("click", function () {
      file.click();
    });
    file.addEventListener("change", function () {
      if (file.files && file.files[0]) sendFile(file.files[0]);
      file.value = "";
    });
    go.addEventListener("click", sendText);
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendText();
      }
    });
  }

  function sendText() {
    var text = (input.value || "").trim();
    if (!text || !state) return;
    input.value = "";
    say("");
    var bubble = add({ from: "you", text: text, files: [] }, true);
    pending.push({ text: text, node: bubble });
    call("send", { visitor: state.visitor, token: state.token, text: text })
      .then(function () {
        soon();
      })
      .catch(failed);
  }

  function sendFile(chosen) {
    if (!state) return;
    if (chosen.size > 10 * 1024 * 1024) {
      say("A file is at most 10 MB.");
      return;
    }
    say("Sending " + chosen.name + "…");
    var form = new FormData();
    form.append("key", key);
    form.append("visitor", state.visitor);
    form.append("token", state.token);
    form.append("file", chosen);
    fetch(api + "upload", { method: "POST", body: form })
      .then(read)
      .then(function () {
        say("");
        soon();
      })
      .catch(failed);
  }

  function failed(error) {
    if (error.status === 403) {
      save(null);
      showForm();
    }
    say(error.message);
  }

  function add(message, sending) {
    var bubble = el("div", "msg " + message.from + (sending ? " sending" : ""));
    if (message.from !== "you" && message.name) {
      var who = el("span", "who");
      who.textContent = message.name;
      bubble.appendChild(who);
    }
    if (message.text) bubble.appendChild(document.createTextNode(message.text));
    (message.files || []).forEach(function (f) {
      if (!/^https:\/\//.test(f.url) && f.url.indexOf(hub + "/") !== 0) return;
      if (f.picture) {
        var img = el("img");
        img.src = f.url;
        img.alt = f.name;
        bubble.appendChild(img);
      }
      var link = el("a");
      link.href = f.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = f.name;
      bubble.appendChild(link);
    });
    body.appendChild(bubble);
    body.scrollTop = body.scrollHeight;
    return bubble;
  }

  function received(data) {
    var fresh = false;
    (data.messages || []).forEach(function (message) {
      if (shown[message.id]) return;
      shown[message.id] = true;
      last = Math.max(last, message.id);
      if (message.from === "you" && pending.length) {
        var waiting = pending[0];
        if (waiting.text === message.text) {
          pending.shift();
          waiting.node.remove();
        }
      }
      add(message, false);
      if (message.from !== "you") fresh = true;
    });
    if (fresh && !open) dot.style.display = "block";
  }

  function fetchNow() {
    if (!state) return Promise.resolve();
    return call("messages", {
      visitor: state.visitor,
      token: state.token,
      after: last,
    })
      .then(function (data) {
        backoff = 1;
        save({ visitor: state.visitor, token: state.token });
        if (data.greeting && !body.querySelector(".greet")) {
          var hello = el("div", "msg greet");
          hello.textContent = data.greeting;
          body.insertBefore(hello, body.firstChild);
        }
        received(data);
      })
      .catch(function (error) {
        if (error.status === 403) {
          save(null);
          if (open) showForm();
        } else if (error.status === 429) {
          backoff = Math.min(backoff * 2, 8);
        }
      });
  }

  function poll(delay) {
    clearTimeout(timer);
    timer = setTimeout(function () {
      fetchNow().then(function () {
        if (state) poll((open ? OPEN_EVERY : CLOSED_EVERY) * backoff);
      });
    }, delay);
  }

  function soon() {
    poll(800);
  }

  function toggle(show) {
    open = show;
    panel.className = "panel" + (open ? " open" : "");
    if (open) {
      dot.style.display = "none";
      if (!state) showForm();
      else if (input) input.focus();
      if (state) poll(0);
    }
  }

  launcher.addEventListener("click", function () {
    toggle(!open);
  });
  closer.addEventListener("click", function () {
    toggle(false);
  });

  // --- coming back from the email: ?tbo_chat=<code> opens the chat ---------------------------------
  var params = new URLSearchParams(location.search);
  var code = params.get("tbo_chat");
  if (code) {
    params.delete("tbo_chat");
    var rest = params.toString();
    history.replaceState(
      null,
      "",
      location.pathname + (rest ? "?" + rest : "") + location.hash
    );
    call("resume", { code: code })
      .then(function (data) {
        save({ visitor: data.visitor, token: data.token });
        showChat(data.greeting);
        toggle(true);
      })
      .catch(function (error) {
        save(null);
        toggle(true);
        say(error.message);
      });
  } else if (state) {
    showChat("");
    poll(0);
  }
})();

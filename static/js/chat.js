/* Chat widget: talks to POST /api/chat. All text is inserted with textContent (no XSS).
   After a handoff it also asks GET /api/chat/replies for answers the hosts write in Telegram. */
(function () {
  "use strict";

  var API_URL = "/api/chat";
  var REPLIES_URL = "/api/chat/replies";
  var POLL_EVERY_MS = 15000;
  var POLL_FOR_MS = 30 * 60 * 1000; // same lifetime as a waiting reply on the server
  var POLL_KEY = "casasole.pollUntil";
  var MAX_LENGTH = 500;
  var HOSTS_EMAIL = "ciao@casasole-palermo.example";
  var t = window.CasaSole.t;

  var fab = document.getElementById("chat-fab");
  var panel = document.getElementById("chat-panel");
  var closeBtn = document.getElementById("chat-close");
  var messages = document.getElementById("chat-messages");
  var suggestions = document.getElementById("chat-suggestions");
  var chips = suggestions.querySelector(".chips");
  var form = document.getElementById("chat-form");
  var input = document.getElementById("chat-input");
  var sendBtn = form.querySelector("button");

  var sessionId = makeSessionId();
  var busy = false;
  var started = false; // true after the first question
  var pollTimer = null;

  function makeSessionId() {
    try {
      var saved = window.sessionStorage.getItem("casasole.session");
      if (saved) return saved;
      var id = window.crypto && crypto.randomUUID ? crypto.randomUUID() : String(Date.now());
      window.sessionStorage.setItem("casasole.session", id);
      return id;
    } catch (e) {
      return String(Date.now());
    }
  }

  // --- Opening and closing ----------------------------------------------------

  function openChat() {
    panel.hidden = false;
    fab.classList.remove("has-news");
    fab.setAttribute("aria-expanded", "true");
    document.body.classList.add("chat-open");
    if (!messages.children.length) renderGreeting();
    input.focus();
  }

  function closeChat() {
    panel.hidden = true;
    fab.setAttribute("aria-expanded", "false");
    document.body.classList.remove("chat-open");
    fab.focus();
  }

  fab.addEventListener("click", function () {
    panel.hidden ? openChat() : closeChat();
  });
  closeBtn.addEventListener("click", closeChat);
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !panel.hidden) closeChat();
  });
  document.querySelectorAll("[data-open-chat]").forEach(function (btn) {
    btn.addEventListener("click", openChat);
  });

  // --- Rendering ----------------------------------------------------------------

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function scrollToBottom() {
    messages.scrollTop = messages.scrollHeight;
  }

  function addBubble(role, text) {
    var bubble = el("div", "msg msg-" + role);
    bubble.appendChild(el("p", "msg-text", text));
    messages.appendChild(bubble);
    scrollToBottom();
    return bubble;
  }

  function addHostReply(text) {
    var bubble = el("div", "msg msg-host");
    bubble.appendChild(el("p", "msg-label", t("chat.host_reply")));
    bubble.appendChild(el("p", "msg-text", text));
    messages.appendChild(bubble);
    scrollToBottom();
    if (panel.hidden) fab.classList.add("has-news"); // a dot on the button: something new
  }

  // --- Waiting for the hosts' reply ----------------------------------------------

  function pollUntil() {
    try {
      return Number(window.sessionStorage.getItem(POLL_KEY)) || 0;
    } catch (e) {
      return 0;
    }
  }

  function checkReplies() {
    if (Date.now() > pollUntil()) {
      window.clearInterval(pollTimer);
      pollTimer = null;
      return;
    }
    fetch(REPLIES_URL + "?session_id=" + encodeURIComponent(sessionId))
      .then(function (response) {
        return response.ok ? response.json() : null;
      })
      .then(function (body) {
        if (!body || !body.replies) return;
        body.replies.forEach(function (text) {
          if (messages.children.length === 0) renderGreeting();
          addHostReply(text);
        });
      })
      .catch(function () {}); // offline for a moment: the next check will try again
  }

  function startWaitingForHosts(restart) {
    if (restart) {
      try {
        window.sessionStorage.setItem(POLL_KEY, String(Date.now() + POLL_FOR_MS));
      } catch (e) {
        return; // no storage: no polling
      }
    }
    if (!pollTimer && Date.now() < pollUntil()) {
      pollTimer = window.setInterval(checkReplies, POLL_EVERY_MS);
    }
  }

  function renderGreeting() {
    var bubble = addBubble("bot", t("chat.greeting"));
    bubble.classList.add("msg-greeting");
  }

  function renderSuggestions() {
    chips.textContent = "";
    ["chat.s1", "chat.s2", "chat.s3", "chat.s4"].forEach(function (key) {
      var chip = el("button", "chip", t(key));
      chip.type = "button";
      chip.addEventListener("click", function () {
        ask(t(key));
      });
      chips.appendChild(chip);
    });
    suggestions.hidden = started;
  }

  function renderSources(bubble, sources) {
    if (!sources || !sources.length) return;
    var details = el("details", "sources");
    details.appendChild(el("summary", null, t("chat.sources") + " (" + sources.length + ")"));
    var list = el("ul");
    sources.forEach(function (source) {
      var item = el("li");
      item.appendChild(el("strong", null, source.title));
      item.appendChild(el("span", null, source.snippet));
      list.appendChild(item);
    });
    details.appendChild(list);
    bubble.appendChild(details);
  }

  function renderHandoff(bubble, question) {
    var body = t("chat.mail_body", { question: question });
    var link = el("a", "btn btn-lemon handoff", t("chat.handoff"));
    link.href =
      "mailto:" + HOSTS_EMAIL +
      "?subject=" + encodeURIComponent(t("chat.mail_subject")) +
      "&body=" + encodeURIComponent(body);
    bubble.appendChild(link);
  }

  function showTyping() {
    var bubble = el("div", "msg msg-bot typing");
    bubble.setAttribute("aria-label", t("chat.typing"));
    bubble.setAttribute("role", "status");
    for (var i = 0; i < 3; i++) bubble.appendChild(el("span", "dot"));
    messages.appendChild(bubble);
    scrollToBottom();
    return bubble;
  }

  function setBusy(value) {
    busy = value;
    input.disabled = value;
    sendBtn.disabled = value;
    chips.querySelectorAll("button").forEach(function (b) {
      b.disabled = value;
    });
  }

  // --- Talking to the API -------------------------------------------------------

  function errorMessage(response, body) {
    if (response.status === 429) {
      var seconds = response.headers.get("Retry-After") || "30";
      return t("chat.error_rate", { seconds: seconds });
    }
    if (response.status === 422 && body && typeof body.detail === "string") {
      return t("chat.error_too_long", { max: MAX_LENGTH });
    }
    return t("chat.error_generic");
  }

  function ask(question) {
    question = (question || "").trim();
    if (!question || busy) return;
    if (question.length > MAX_LENGTH) {
      addBubble("error", t("chat.error_too_long", { max: MAX_LENGTH }));
      return;
    }
    started = true;
    suggestions.hidden = true;
    addBubble("user", question);
    input.value = "";
    setBusy(true);
    var typing = showTyping();

    fetch(API_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: question, lang: window.CasaSole.getLang(), session_id: sessionId }),
    })
      .then(function (response) {
        return response
          .json()
          .catch(function () {
            return null;
          })
          .then(function (body) {
            typing.remove();
            if (!response.ok || !body) {
              addBubble("error", errorMessage(response, body));
              return;
            }
            var bubble = addBubble("bot", body.answer);
            if (body.needs_human_handoff) {
              bubble.classList.add("msg-handoff");
              renderHandoff(bubble, question);
              startWaitingForHosts(true);
            } else {
              renderSources(bubble, body.sources);
            }
            scrollToBottom();
          });
      })
      .catch(function () {
        typing.remove();
        addBubble("error", t("chat.error_network"));
      })
      .finally(function () {
        setBusy(false);
        input.focus();
      });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    ask(input.value);
  });

  // When the language changes: new suggestions; greeting re-rendered if nothing was asked yet.
  document.addEventListener("casasole:langchange", function () {
    renderSuggestions();
    if (!started && messages.children.length) {
      messages.textContent = "";
      renderGreeting();
    }
  });

  renderSuggestions();
  startWaitingForHosts(false); // after a page reload, keep waiting if a handoff is recent
  // A link ending with #chat (e.g. shared with a recruiter) opens the assistant right away.
  if (window.location.hash === "#chat") openChat();
})();

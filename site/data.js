// Shared data and helpers for both versions of the practice site.
const QUOTES = [
  { text: "Small steps taken every day add up to a long road travelled.", author: "Unknown", tags: ["inspirational", "life"] },
  { text: "A tool you trust is worth more than a tool you admire.", author: "Unknown", tags: ["work"] },
  { text: "Begin where you are, with what you have, and keep going.", author: "Unknown", tags: ["inspirational"] },
  { text: "The best time to fix a leak is before the storm arrives.", author: "Unknown", tags: ["life", "work"] },
  { text: "Courage is doing the next right thing while still afraid.", author: "Unknown", tags: ["inspirational"] },
  { text: "My code worked on the first try, so I checked it twice.", author: "Unknown", tags: ["humor", "work"] },
  { text: "Every expert you admire was once a beginner who kept at it.", author: "Unknown", tags: ["inspirational", "work"] },
  { text: "Rest is part of the work, not a break from it.", author: "Unknown", tags: ["life"] },
  { text: "I would tell a joke about caching, but you have heard it already.", author: "Unknown", tags: ["humor"] },
  { text: "Kindness costs nothing and still pays back with interest.", author: "Unknown", tags: ["life"] },
];

function login(formId, userId, passId, errorId) {
  document.getElementById(formId).addEventListener("submit", (ev) => {
    ev.preventDefault();
    const user = document.getElementById(userId).value;
    const pass = document.getElementById(passId).value;
    if (user === "demo" && pass === "demo") {
      localStorage.setItem("user", user);
      location.href = "quotes.html";
    } else {
      document.getElementById(errorId).textContent = "Wrong username or password.";
    }
  });
}

function requireLogin() {
  if (localStorage.getItem("user")) return true;
  document.body.innerHTML = '<p>Please <a href="login.html">log in</a> first.</p>';
  return false;
}

function tagParam() {
  return new URLSearchParams(location.search).get("tag") || "";
}

function allTags() {
  return [...new Set(QUOTES.flatMap((q) => q.tags))].sort();
}

function render(id, items, template) {
  document.getElementById(id).innerHTML = items.map(template).join("");
}

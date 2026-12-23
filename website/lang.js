// The language choice is read and written only here, so an account sync can be added later.
const languages = ["en", "nl", "de"];

// It is kept in a cookie and in localStorage. Browsers can block either one by throwing.
function attempt(action) {
  try {
    return action();
  } catch {
    return undefined;
  }
}

function readChoice() {
  return [
    attempt(() => document.cookie.match(/(?:^|; )eps_lang=([^;]*)/)?.[1]),
    attempt(() => localStorage.getItem("eps_lang")),
  ].find((value) => languages.includes(value));
}

function saveChoice(lang) {
  const secure = location.protocol === "https:" ? "; Secure" : "";
  attempt(() => {
    document.cookie = `eps_lang=${lang}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
  });
  attempt(() => localStorage.setItem("eps_lang", lang));
}

function browserLanguage() {
  const wanted = (navigator.languages || []).map(
    (tag) => tag.toLowerCase().split("-")[0],
  );
  return wanted.find((lang) => languages.includes(lang)) || "en";
}

document.addEventListener("click", (event) => {
  const link = event.target.closest?.("a[data-lang]");
  if (link) saveChoice(link.dataset.lang);
});

// Only / ever redirects. Reload and Back keep the page the visitor was on.
const visit = performance.getEntriesByType("navigation")[0]?.type;
if (
  location.pathname === "/" &&
  visit !== "reload" &&
  visit !== "back_forward"
) {
  const from = document.referrer.startsWith(location.origin + "/")
    ? new URL(document.referrer).pathname
    : "";
  let lang;
  if (/^\/(nl|de)(\/|$)/.test(from)) {
    // Only the selector links here from a translated page. A new tab skips the click handler.
    saveChoice("en");
    lang = "en";
  } else {
    // Following a link within / must not redirect when saving is blocked.
    lang = readChoice() || (from === "/" ? "en" : browserLanguage());
  }
  if (lang !== "en")
    location.replace(`/${lang}/${location.search}${location.hash}`);
}

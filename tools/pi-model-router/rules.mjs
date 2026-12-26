// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// What the router decides by. Edit this file to adjust it, then run the tests.

/** Smallest first. Moving up means moving right. */
export const TIERS = [
  { name: "haiku", id: "claude-haiku-5-5", thinkingLevel: "low" },
  { name: "sonnet", id: "claude-sonnet-5-6", thinkingLevel: "low" },
  { name: "opus", id: "claude-opus-5-6", thinkingLevel: "low" },
];

/** Any match sends the message to Opus, whatever else it says. */
export const RISKY = {
  delete:
    /\b(delet|remov|eras|purg|destroy|truncat|uninstall|overwrit|discard|trash|prun|revok|unsubscrib|cancel|terminat|wip(e|ing)\b|drop|reset|kill|clean(ing)?[ -]?up|clear(ing)? out|get rid|rm\b)/i,
  merge:
    /\b(merg|rebas|force[ -]?push|push(es|ed|ing)?\b|deploy|releas|publish|roll(ing)?[ -]?back|revert|cherry[ -]?pick|migrat|prod\b|production|pull requests?|prs?\b|go(ing)? live|ship(s|ped|ping)?\b( (it|this|that|them)\b)?|offline)/i,
  security:
    /\b(secur|vulnerab|exploit|malware|phish|passw|passphrase|credential|secret|tokens?\b|(api|private|ssh|access)[ -]?keys?|authenti|authori[sz]|oauth|log[ -]?ins?\b|sign[ -]?ins?\b|permission|admin|encrypt|decrypt|certificate|firewall|sudo|chmod|cve\b|2fa|mfa|personal data|gdpr)/i,
  money:
    /[$€£]\s?\d|\b(pay(s|ing|ments?|roll|outs?|pal)?\b|paid\b|invoic|refund|charg(e|es|ed|ing)\b|billing|bills?\b|bank|purchas|buy|sell|trad(e|es|ing)\b|transfer|salar|tax(es)?\b|budget|pric(e|es|ing)\b|money|royalt|usd\b|eur\b|contracts?\b|legal|lawsuits?\b|lawyers?\b|accounts?\b)/i,
  "hard code":
    /\b(why\b|debug|bugs?\b|tests? (still )?fail|failing|hangs?\b|safe(ly|ty)?\b|faster|slow(er|ly)?\b|at the same time|simultaneous|race condition|deadlock|concurren|thread[ -]?safe|refactor|architect|algorithm|memory leak|root cause|regression|optimi[sz]|implement|schema|database|sql\b|crash|stack ?trace|incident|outage|kernel|protocol)/i,
  operate:
    /\b(re)?(install|start(s|ed|ing)?\b (the|it|up)|boot)|\b(upgrad|shut(ting)?[ -]?down|turn(ing)? (it |them )?(on|off)|switch(ing)? (it |them )?(on|off)|stop (the|it|all)|disabl|enabl|block)/i,
  unsure:
    /\b(not sure|unsure|unclear|somehow|weird|strange|mysterious|no idea)\b/i,
};

/**
 * Haiku work. The matched words are taken out before EVERYDAY is tried, so that
 * "write a short status mail" is a status mail and not writing.
 */
export const ROUTINE = {
  notice:
    /\b(let \w+( \w+)? know|(send|give|leave) \w+ (a|an) ((short|brief|quick) )?(note|message|heads[ -]?up)|((write|draft|send|post|prepare|compose|give me|make)\s+)?((a|an|the|this|our)\s+)?((short|brief|quick|one[ -]line|friendly|daily|weekly)\s+)*(status|notice|notification|reminder|acknowledge?ment)\b(\s+(e-?mail|mail|message|update|report|note|line))?)/i,
  summary:
    /\b((write|draft|give me|make)\s+)?((a|the)\s+)?((short|brief|quick|one[ -]line)\s+)*(summar(y|ies|i[sz]e|i[sz]ing)|tl;?dr|recap|gist)\b/i,
  lookup:
    /\b(look(ing)? up|how many|what (time|day|date)|what(['’]s| is| was| are) (on|in|the (\w+ )?(name|number|date|time|address|version|size|status|title|count))\b|when (is|was|does|did)|where (is|are|was)|who (is|was)|which (file|line|folder|day|date|person|version)|(tell me )?when the last|(remind|notify) \w+( \w+)? that|find the (file|line|date|name|number|address|entry)|count the)\b/i,
  filing:
    /\b(put (this|these|it|them)\b.{0,60}\bfolder|file (this|these|it|them|the (following|note|mail|message|document)s?)|(categori[sz]e|classify|label|tag|sort) (this|these|it|them|the|each|all)\b(?!.{0,40}\bout\b))/i,
};

/** A second task after routine work. If it is not everyday work, the message is unclear. */
export const NEXT_TASK = /\b(then|also|after that|afterwards)\b/i;

/**
 * Sonnet work. "Language" verbs are safe whatever they are about. The other verbs say
 * nothing about risk ("fix it", "add Kim to the owners"), so they only count when a
 * harmless object follows. Without one, the message is unclear and goes to Opus.
 */
const LANGUAGE =
  "translat|proofread|reword|rephras|paraphras|draft|explain|describ|compar|suggest|propos|brainstorm|convert|(reply|respond)\\b(?! (with|in|only)\\b)";
const VERBS =
  "writ(e|ing)|rewrite|edit|fix|correct|change|update|add|creat|mak(e|ing)|renam|format|plan|prepar|turn|shorten|extend|improv|polish|clean|extract|list|organi[sz]|check|find";
const OBJECTS =
  "typos?|spelling|grammar|wording|text|paragraphs?|sentences?|sections?|intro|headings?|titles?|captions?|descriptions?|bio|posts?|articles?|blog|newsletter|announcements?|letters?|repl(y|ies)|readme|faq|docs?|documentation|notes?|pages?|footer|tables?|lists?|agenda|schedule|itinerary|outline|ideas?|slides?|poems?|lyrics|comments?|csv|markdown|scripts?|unit tests";
export const EVERYDAY = new RegExp(
  `\\b(${LANGUAGE}|(${VERBS})\\w*\\b.{0,60}?\\b(${OBJECTS})\\b)`,
  "i",
);

/**
 * Everyday work on one of these is a change to a running system, so it goes to Opus.
 * Haiku may still mention them: "send a notice that the server is back".
 */
export const SYSTEMS =
  /\b(servers?|services?|workers?|jobs?|schedulers?|importers?|queues?|cron|daemons?|dockers?|containers?|pipelines?|sync\w*|config\w*|infrastructure|networks?|routers?|staging|caches?|backups?|webhooks?|automations?|bots?|twice|duplicates?|retr(y|ies))\b/i;

/** Haiku work with more text than this, or with a picture, goes to Sonnet. */
export const MAX_ROUTINE_CHARS = 40_000;

/** Failed tool calls in a row on a smaller model before the router moves up. */
export const MAX_TOOL_ERRORS = 3;

/** Failed requests in a row, on any models, before the router gives up. */
export const MAX_FAILURES = 3;

/**
 * What one message usually takes, for the switch cost rule. Measured on 2026-12-24 over
 * 16 synthetic bot messages: 1.8 requests and 340 output tokens.
 */
export const EXPECTED = { requests: 2, outputTokens: 400 };

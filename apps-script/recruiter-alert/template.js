/**
 * Recruiter alert: the reply draft's text. Edit the wording here; nothing else needs to change.
 *
 * {firstName} becomes the sender's first name from their From header, or "there" when the header has no usable
 * name. The draft is only saved in Gmail, never sent: Alex reads it, edits it and presses Send himself.
 * A template can't tell whether a role fits, so it stays neutral and asks for the facts that decide it.
 */
const DRAFT_TEMPLATE = [
  'Hi {firstName},',
  '',
  "Thanks for reaching out. I'd like to hear more about the role. Could you share the pay range, whether it's " +
    "remote or in office, and the main tech stack? I'm also open to a quick call to talk through next steps.",
  '',
  'Alex',
].join('\n');

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { DRAFT_TEMPLATE };
}

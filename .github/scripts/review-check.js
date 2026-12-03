// ----------------------------------------------------------------------------
// Review check used by CI_issue_closed.yml (acta, sections 5 and 7).
// The team does not use pull requests: the review of a task is a comment in its
// issue. An issue may stay closed when its LAST review comment either:
//
//   1. approves it: heading "## Revisión de", every checklist item ticked
//      ("- [x]", none "- [ ]") and a "Resultado" line with "✅ Aprobado" and
//      without "❌"; or
//   2. requests changes ("❌ Cambios solicitados", without "✅") and is followed
//      by a comment of the Responsable with the heading "## Cambios aplicados"
//      that cites a commit of the repository (#50). No second review is needed
//      for what the reviewer already commented. The cited commit must be newer
//      than the review: both its author and its committer date must be later,
//      so an older commit that is only cited, or rebased after the review, does
//      not count as the fix.
//
// In both cases the review must be written by someone who is neither the
// Responsable of the Seguimiento table (assignees only as a fallback) nor the
// author of a "(#N)" commit of the issue in trunk (#49).
// Code blocks and inline code are ignored: a quoted template is not a review
// nor a "Cambios aplicados" comment (#49).
//
// Tests: node --test .github/scripts/review-check.test.js
// ----------------------------------------------------------------------------

const REVIEW_HEADING = /^##\s+Revisión de/m;
const APPLIED_HEADING = /^##\s+Cambios aplicados/m;
const RESULT_LINE = /^\*\*Resultado:\*\*.*$/m;
const SHA_CANDIDATE = /\b[0-9a-f]{7,40}\b/g;
// Upper bound of commit lookups per "Cambios aplicados" comment.
const MAX_SHAS_PER_COMMENT = 10;

const MESSAGES = {
  noReview:
    'No hay ningún comentario de revisión (`## Revisión de <rama>`, plantilla en CONTRIBUTING.md).',
  invalidReview:
    'La última revisión no cumple los requisitos: todos los puntos marcados (`- [x]`) y `**Resultado:** ✅ Aprobado` (sin `❌`), o bien `**Resultado:** ❌ Cambios solicitados` (sin `✅`), y escrita por alguien distinto del responsable ni de quien hizo commits (#N) de la issue en trunk.',
  noChangesApplied:
    'La última revisión pide cambios y no hay después un comentario del responsable con el encabezado `## Cambios aplicados` que cite el commit de la corrección (CONTRIBUTING, sección 9).',
  staleCommit: (sha) =>
    `El commit \`${sha}\` existe, pero es anterior a la última revisión: la corrección tiene que ser un commit nuevo.`,
};

// Removes fenced blocks and inline code. An unclosed fence runs to the end.
function stripCode(body) {
  let fence = null;
  const kept = [];
  for (const line of (body || '').split(/\r?\n/)) {
    const [, marker, rest] = line.match(/^\s*(`{3,}|~{3,})(.*)$/) || [];
    if (fence) {
      if (marker && marker.startsWith(fence) && !rest.trim()) fence = null;
    } else if (marker && !(marker[0] === '`' && rest.includes('`'))) {
      fence = marker;
    } else {
      kept.push(line);
    }
  }
  return kept.join('\n').replace(/(`+)(?:(?!\1).)+\1/g, '');
}

// Logins of whoever committed work for the issue: non-merge commits of trunk
// whose subject ends with "(#N)". Merge commits do not count.
function commitAuthors(issueNumber, commits) {
  const reference = new RegExp(`\\(#${issueNumber}\\)\\s*$`);
  return commits
    .filter((c) => c.parents.length < 2)
    .filter((c) => reference.test(c.commit.message.split('\n')[0]))
    // c.author is null when the commit email has no GitHub account: use the git name.
    .map((c) => (c.author ? c.author.login : c.commit.author.name).toLowerCase());
}

const login = (comment) => comment.user.login.toLowerCase();

// Responsable = row of the Seguimiento table; assignees only as fallback
// (the reviewer may stay assigned while the issue is "En revisión").
function responsables(issue) {
  const owner = ((issue.body || '').match(/\*\*Responsable\*\*\s*\|\s*@?([A-Za-z0-9-]+)/) || [])[1];
  return owner ? [owner.toLowerCase()] : (issue.assignees || []).map((a) => a.login.toLowerCase());
}

function resultLine(body) {
  return (body.match(RESULT_LINE) || [''])[0];
}

function isApproval(comment, excluded) {
  const result = resultLine(comment.body);
  return (
    !/- \[ \]/.test(comment.body) &&
    /- \[x\]/i.test(comment.body) &&
    result.includes('✅ Aprobado') &&
    !result.includes('❌') &&
    !excluded.includes(login(comment))
  );
}

// A change request may leave items unticked: they are what has to be fixed.
function isChangeRequest(comment, excluded) {
  const result = resultLine(comment.body);
  return result.includes('❌ Cambios solicitados') && !result.includes('✅') && !excluded.includes(login(comment));
}

function shaCandidates(body) {
  return [...new Set(body.match(SHA_CANDIDATE) || [])].slice(0, MAX_SHAS_PER_COMMENT);
}

// A fix counts only if it was both authored and committed after the review.
// A commit older than the review that is rebased later keeps its old author date.
function isAfter(dates, time) {
  return Math.min(Date.parse(dates.authored), Date.parse(dates.committed)) > time.getTime();
}

/**
 * Decides whether a closed issue has a registered review.
 *
 * @param {object} args
 * @param {object} args.issue          issue payload (number, body, assignees)
 * @param {object[]} args.comments     issue comments in chronological order
 * @param {object[]} [args.commits]    trunk commits since the issue was created (API shape)
 * @param {(sha: string) => Promise<{authored: string, committed: string} | null>} args.commitDates
 *        author and committer dates (ISO 8601) of the commit with that (short)
 *        SHA, or null when the repository has no such commit
 * @returns {Promise<{ok: boolean, reason?: string, commit?: string, problems: string[]}>}
 */
async function checkReview({ issue, comments, commits = [], commitDates }) {
  const excluded = [...responsables(issue), ...commitAuthors(issue.number, commits)];
  const human = comments
    .filter((c) => c.user.type !== 'Bot')
    .map((c) => ({ ...c, body: stripCode(c.body) }));
  const reviews = human.filter((c) => REVIEW_HEADING.test(c.body));

  if (reviews.length === 0) {
    return { ok: false, problems: [MESSAGES.noReview] };
  }

  const last = reviews[reviews.length - 1];
  if (isApproval(last, excluded)) {
    return { ok: true, reason: 'approved', problems: [] };
  }
  if (!isChangeRequest(last, excluded)) {
    return { ok: false, problems: [MESSAGES.invalidReview] };
  }

  const lastAt = new Date(last.created_at);
  const applied = human.filter(
    (c) => new Date(c.created_at) > lastAt && responsables(issue).includes(login(c)) && APPLIED_HEADING.test(c.body)
  );
  const stale = [];
  for (const comment of applied) {
    for (const sha of shaCandidates(comment.body)) {
      const dates = await commitDates(sha);
      if (!dates) continue;
      if (isAfter(dates, lastAt)) {
        return { ok: true, reason: 'changes-applied', commit: sha, problems: [] };
      }
      stale.push(sha);
    }
  }
  return { ok: false, problems: [MESSAGES.noChangesApplied, ...stale.map((sha) => MESSAGES.staleCommit(sha))] };
}

module.exports = { checkReview, stripCode, commitAuthors, MESSAGES };

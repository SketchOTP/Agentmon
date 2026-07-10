import type { MoveSkill } from "@/lib/api";

export type MoveRecommendation = {
  skillId: string;
  score: number;
  reasons: string[];
};

const EXCLUDED_STATUSES = new Set([
  "archived",
  "rejected",
  "tombstoned",
  "deprecated",
  "proposed",
]);

const STATUS_BOOST: Record<string, number> = {
  active: 8,
  mastered: 8,
  probation: 6,
  candidate: 1,
};

const STOP_WORDS = new Set([
  "the",
  "and",
  "for",
  "with",
  "this",
  "that",
  "from",
  "your",
  "have",
  "what",
  "when",
  "where",
  "which",
  "about",
  "into",
  "need",
  "help",
  "please",
  "task",
  "battle",
]);

function tokenize(text: string): string[] {
  const tokens = text.toLowerCase().match(/\b[a-z][a-z0-9_-]{2,}\b/g) ?? [];
  return tokens.filter((token) => !STOP_WORDS.has(token));
}

function uniqueReasons(reasons: string[]): string[] {
  return [...new Set(reasons)];
}

function scoreMove(prompt: string, skill: MoveSkill): MoveRecommendation | null {
  const status = skill.status.toLowerCase();
  if (EXCLUDED_STATUSES.has(status)) {
    return null;
  }

  const promptTokens = new Set(tokenize(prompt));
  if (promptTokens.size === 0) {
    return null;
  }

  const reasons: string[] = [];
  let score = STATUS_BOOST[status] ?? 0;

  const moveTokens = tokenize(`${skill.name} ${skill.purpose}`);
  const matchedKeywords = moveTokens.filter((token) => promptTokens.has(token));
  if (matchedKeywords.length > 0) {
    score += matchedKeywords.length * 12;
    reasons.push(`Matched prompt keyword: "${matchedKeywords[0]}"`);
  }

  const domain = skill.domain.trim();
  const domainToken = domain.toLowerCase();
  if (domainToken && domainToken !== "general") {
    const domainInPrompt =
      prompt.toLowerCase().includes(domainToken) || promptTokens.has(domainToken);
    if (domainInPrompt) {
      score += 15;
      reasons.push(`Domain match: ${domain}`);
    }
  }

  const negativeCount = skill.usage.hurt_count + skill.usage.irrelevant_count;
  if (negativeCount > 0) {
    score -= Math.min(negativeCount * 0.4, 4);
    if (negativeCount >= 2) {
      reasons.push("Higher negative usage history");
    }
  } else if (skill.usage.usage_count > 0) {
    score += 1;
    reasons.push("Low negative usage history");
  }

  const hasPrimaryMatch =
    matchedKeywords.length > 0 ||
    (domainToken !== "general" &&
      (prompt.toLowerCase().includes(domainToken) || promptTokens.has(domainToken)));

  if (!hasPrimaryMatch || score < 6) {
    return null;
  }

  return {
    skillId: skill.id,
    score,
    reasons: uniqueReasons(reasons),
  };
}

/** Deterministic move suggestions from prompt text and local move metadata. */
export function recommendMoves(
  prompt: string,
  skills: MoveSkill[],
): MoveRecommendation[] {
  const trimmed = prompt.trim();
  if (!trimmed) {
    return [];
  }

  return skills
    .map((skill) => scoreMove(trimmed, skill))
    .filter((item): item is MoveRecommendation => item !== null)
    .sort((left, right) => {
      if (right.score !== left.score) {
        return right.score - left.score;
      }
      return left.skillId.localeCompare(right.skillId);
    });
}

export function recommendationMap(
  recommendations: MoveRecommendation[],
): Map<string, string[]> {
  return new Map(recommendations.map((item) => [item.skillId, item.reasons]));
}

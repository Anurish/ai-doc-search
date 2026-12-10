export type AutomaticExecutionMode = "basic" | "agent";

// This is only a conservative mode router. It never interprets evidence or generates an answer.
const agenticIntentPhrases = [
  "compare", "contrast", "calculate", "compute", "assuming", "assume that",
  "personally pay", "personal expense", "what if", "critically", "evaluate",
  "assess", "analyze", "analyse", "recommend", "operational weakness",
  "consequence", "implication", "synthesize", "synthesise", "summarize",
  "summarise", "why", "reason", "reasoning", "tradeoff", "trade-off",
];

const followUpReferences = ["that", "those", "these", "instead", "same", "previous", "earlier"];

export function automaticExecutionMode(question: string, hasConversationHistory: boolean): AutomaticExecutionMode {
  const normalized = question.toLowerCase();
  if (agenticIntentPhrases.some((phrase) => normalized.includes(phrase))) return "agent";
  if (hasConversationHistory && followUpReferences.some((word) => normalized.includes(word))) return "agent";
  return "basic";
}

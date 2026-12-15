"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { automaticExecutionMode } from "@/lib/automatic-research";
import { ChatTurn, ScopePicker } from "./chat";
import dynamic from "next/dynamic";
import { Icon, Library } from "./library";
import "./studio.css";
const Graph = dynamic(() => import("./graph"), { loading: () => <p role="status">Loading graph…</p> });
import { useAuth } from "@/lib/auth";
import Link from "next/link";
import type {
  ChatMessage,
  Conversation,
  DocumentItem,
  Organization,
  Workspace,
} from "@/lib/types";

type ResearchMode = "auto" | "basic" | "semantic" | "agent";
type CloudProvider = "groq" | "gemini" | "openai";
type ResearchStatus = {
  semantic_configured: boolean;
  cloud_configured: boolean;
  cloud_providers?: CloudProvider[];
  semantic_memory_configured?: boolean;
  graph_inference_configured?: boolean;
};
type PendingApproval = {
  provider: CloudProvider;
  expiresAt: string;
  decide: (decision: "approve" | "decline" | "expired") => void;
};
type AutomaticPlan = {
  sufficient: boolean;
  source_ids: string[];
  approval?: { approval_id: string; expires_at: string; provider: CloudProvider } | null;
};
const providerName = (provider: CloudProvider) =>
  provider === "groq" ? "Groq" : provider === "openai" ? "OpenAI" : "Gemini";

type Tab = "documents" | "chat" | "graph" | "settings";
function redactUnavailable(history: ChatMessage[], documents: DocumentItem[]) {
  const available = new Set(documents.map(d => d.id));
  const missing = (message: ChatMessage) => message.role === "assistant" &&
    (message.document_ids?.some(id => !available.has(id)) || message.citations.some(c => !available.has(c.document_id)));
  if (!history.some(missing)) return history;
  return history.map(item => missing(item)
    ? {...item, content: "This answer used evidence that is no longer available.",
      citations: [], execution_trace: null, execution_details: [], research_steps: [],
      research_notice: null, research_mode: null, cloud_requests: null}
    : item);
}

export default function WorkspacePage() {
  const router = useRouter();
  const { user, loading: authLoading, logout } = useAuth();
  const [tab, setTab] = useState<Tab>("documents");
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [organizationId, setOrganizationId] = useState("");
  const [workspaceId, setWorkspaceId] = useState("");
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [scopeOverride, setScopeOverride] = useState<string[] | null>(null);
  const [pendingQuestion, setPendingQuestion] = useState("");
  const [question, setQuestion] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [organizationSlug, setOrganizationSlug] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [workspaceSlug, setWorkspaceSlug] = useState("");
  const [refreshError, setRefreshError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [researchMode, setResearchMode] = useState<ResearchMode>("auto");
  const [effectiveOn, setEffectiveOn] = useState("");
  const [extractRelationships, setExtractRelationships] = useState(false);
  const [cloudConsent, setCloudConsent] = useState(false);
  const [approval, setApproval] = useState<PendingApproval>();
  const [progress, setProgress] = useState("");
  const [semanticMemory, setSemanticMemory] = useState(false);
  const [memoryNotice, setMemoryNotice] = useState("");
  const [researchStatus, setResearchStatus] = useState<ResearchStatus>();
  const [selectedProvider, setSelectedProvider] = useState<CloudProvider>();
  const [routingPreference, setRoutingPreference] = useState("balanced");
  const autoRoute = researchMode === "auto" && !selectedProvider;
  const primaryProvider = selectedProvider ?? researchStatus?.cloud_providers?.[0] ?? "gemini";
  const submissionInProgress = useRef(false);
  const [indexingId, setIndexingId] = useState<string | null>(null);
  const [loadingWorkspace, setLoadingWorkspace] = useState(true);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [loadedWorkspaceKey, setLoadedWorkspaceKey] = useState("");
  const [conversationSearch, setConversationSearch] = useState("");
  const [error, setError] = useState("");
  const [selectionLoadedFor, setSelectionLoadedFor] = useState<string | null>(null);
  const messagesPaneRef = useRef<HTMLDivElement>(null);
  const composerFormRef = useRef<HTMLFormElement>(null);
  const conversationIdRef = useRef(conversationId);
  const userId = user?.id;
  useEffect(() => {
    if (!userId) return;
    let active = true;
    api.get<ResearchStatus>("/research/status")
      .then((status) => { if (active) setResearchStatus(status); })
      .catch(() => { if (active) setResearchStatus(undefined); });
    return () => { active = false; };
  }, [userId]);
  const selectionStorageKey = userId ? `documind_selection_${userId}` : null;
  const selectionReady = selectionStorageKey !== null && selectionLoadedFor === selectionStorageKey;
  const workspaceKey = `${organizationId}:${workspaceId}`;

  const indexingPending = documents.some((document) =>
    document.status === "uploaded" || document.status === "processing" || document.policy_sync_pending,
  );
  useEffect(() => {
    if (loadedWorkspaceKey !== workspaceKey || busy || sending) return;
    let active = true;
    let timer: number;
    let fetching = false;
    const poll = async () => {
      if (fetching) return;
      fetching = true;
      window.clearTimeout(timer);
      try {
        const items = await api.get<DocumentItem[]>(
          "/organizations/" + organizationId + "/workspaces/" + workspaceId + "/documents",
        );
        if (active) {
          setDocuments(items);
          setMessages(history => redactUnavailable(history, items));
          setRefreshError(false);
        }
      } catch {
        if (active) setRefreshError(true);
      } finally {
        fetching = false;
        if (active) timer = window.setTimeout(poll, indexingPending ? 1800 : 30000);
      }
    };
    timer = window.setTimeout(poll, indexingPending ? 1800 : 30000);
    window.addEventListener("focus", poll);
    return () => { active = false; window.clearTimeout(timer); window.removeEventListener("focus", poll); };
  }, [organizationId, workspaceId, indexingPending, busy, sending, loadedWorkspaceKey, workspaceKey, documents]);

  useEffect(() => {
    if (!authLoading && !userId) router.replace("/login");
  }, [authLoading, router, userId]);

  useEffect(() => {
    conversationIdRef.current = conversationId;
  }, [conversationId]);

  useEffect(() => {
    if (!selectionStorageKey) return;
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      const stored = window.localStorage.getItem(selectionStorageKey);
      setOrganizationId("");
      setWorkspaceId("");
      setConversationId("");
      setTab("documents");
      setWorkspaces([]);
      setDocuments([]);
      setConversations([]);
      setMessages([]);
      setScopeOverride(null);
      setQuestion("");
      setLoadingWorkspace(true);
      setLoadingMessages(false);
      setLoadedWorkspaceKey("");


      if (stored) {
        try {
          const selection = JSON.parse(stored) as {
            organizationId?: unknown;
            workspaceId?: unknown;
            conversationId?: unknown;
            tab?: unknown;
          };
          if (typeof selection.organizationId === "string") {
            setOrganizationId(selection.organizationId);
            setLoadingWorkspace(true);
          }
          if (typeof selection.workspaceId === "string") {
            setWorkspaceId(selection.workspaceId);
          }
          if (typeof selection.conversationId === "string") {
            setConversationId(selection.conversationId);
          }
          if (selection.tab === "documents" || selection.tab === "chat" || selection.tab === "graph") {
            setTab(selection.tab);
          }
        } catch {
          window.localStorage.removeItem(selectionStorageKey);
        }
      }
      setSelectionLoadedFor(selectionStorageKey);
    });
    return () => {
      active = false;
    };
  }, [selectionStorageKey]);

  useEffect(() => {
    if (!selectionReady || !selectionStorageKey || !organizationId) return;
    window.localStorage.setItem(
      selectionStorageKey,
      JSON.stringify({ organizationId, workspaceId, conversationId, tab }),
    );
  }, [conversationId, organizationId, selectionReady, selectionStorageKey, tab, workspaceId]);

  useEffect(() => {
    if (!userId || !selectionReady) return;
    let active = true;
    api.get<Organization[]>("/organizations")
      .then((items) => {
        if (!active) return;
        setOrganizations(items);
        setLoadingWorkspace(items.length > 0);
        setOrganizationId((current) =>
          items.some((item) => item.id === current) ? current : (items[0]?.id ?? ""),
        );
      })
      .catch((caught) => {
        if (active) {
          setLoadingWorkspace(false);
          setError(caught instanceof Error ? caught.message : "Unable to load organizations");
        }
      });
    return () => {
      active = false;
    };
  }, [selectionReady, userId]);

  useEffect(() => {
    if (!userId || !selectionReady || !organizationId) return;
    let active = true;
    api.get<Workspace[]>(`/organizations/${organizationId}/workspaces`)
      .then((items) => {
        if (!active) return;
        setWorkspaces(items);
        if (items.length === 0) setLoadingWorkspace(false);
        setWorkspaceId((current) =>
          items.some((item) => item.id === current) ? current : (items[0]?.id ?? ""),
        );
      })
      .catch((caught) => {
        if (active) {
          setLoadingWorkspace(false);
          setError(caught instanceof Error ? caught.message : "Unable to load workspaces");
        }
      });
    return () => {
      active = false;
    };
  }, [organizationId, selectionReady, userId]);

  useEffect(() => {
    if (!userId || !selectionReady || !organizationId || !workspaceId) return;
    if (!workspaces.some((item) => item.id === workspaceId)) {
      return;
    }

    let active = true;
    Promise.all([
      api.get<DocumentItem[]>(
        `/organizations/${organizationId}/workspaces/${workspaceId}/documents`,
      ),
      api.get<Conversation[]>(
        `/organizations/${organizationId}/workspaces/${workspaceId}/conversations`,
      ),
    ])
      .then(([documentItems, conversationItems]) => {
        if (!active) return;
        setDocuments(documentItems);
        setConversations(conversationItems);
        setLoadedWorkspaceKey(workspaceKey);
        const currentConversationId = conversationIdRef.current;
        const nextConversationId = conversationItems.some(
          (item) => item.id === currentConversationId,
        )
          ? currentConversationId
          : (conversationItems[0]?.id ?? "");
        setConversationId(nextConversationId);
        setLoadingMessages(Boolean(nextConversationId));
        setError("");
      })
      .catch((caught) => {
        if (active) {
          setError(caught instanceof Error ? caught.message : "Unable to load workspace");
        }
      })
      .finally(() => {
        if (active) setLoadingWorkspace(false);
      });
    return () => {
      active = false;
    };
  }, [organizationId, selectionReady, userId, workspaceId, workspaceKey, workspaces]);

  useEffect(() => {
    if (
      !userId ||
      !selectionReady ||
      !organizationId ||
      !workspaceId ||
      loadedWorkspaceKey !== workspaceKey ||
      !conversationId ||
      loadingWorkspace
    ) return;

    let active = true;
    api.get<ChatMessage[]>(
      `/organizations/${organizationId}/workspaces/${workspaceId}/conversations/${conversationId}/messages`,
    )
      .then((items) => {
        if (active) {
          setMessages(items);
        }
      })
      .catch((caught) => {
        if (active) {
          setError(caught instanceof Error ? caught.message : "Unable to restore conversation");
        }
      })
      .finally(() => {
        if (active) setLoadingMessages(false);
      });
    return () => {
      active = false;
    };
  }, [
    conversationId,
    loadedWorkspaceKey,
    loadingWorkspace,
    organizationId,
    selectionReady,
    userId,
    workspaceId,
    workspaceKey,
  ]);

  useEffect(() => {
    messagesPaneRef.current?.scrollTo({
      top: messagesPaneRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [approval, loadingMessages, messages, progress, sending]);

  async function createOrganization(event: FormEvent) {
    event.preventDefault();
    if (!userId) return;
    setBusy(true);
    setError("");
    try {
      const created = await api.post<Organization>(
        "/organizations",
        { name: organizationName, slug: organizationSlug },
      );
      setOrganizations((items) => [...items, created]);
      chooseOrganization(created.id);
      setOrganizationName("");
      setOrganizationSlug("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create organization");
    } finally {
      setBusy(false);
    }
  }

  async function createWorkspace(event: FormEvent) {
    event.preventDefault();
    if (!userId || !organizationId) return;
    setBusy(true);
    setError("");
    try {
      const created = await api.post<Workspace>(
        `/organizations/${organizationId}/workspaces`,
        { name: workspaceName, slug: workspaceSlug },
      );
      setWorkspaces((items) => [...items, created]);
      chooseWorkspace(created.id);
      setTab("documents");
      setWorkspaceName("");
      setWorkspaceSlug("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create workspace");
    } finally {
      setBusy(false);
    }
  }

  async function downloadDocument(document: DocumentItem) {
    if (!userId) return;
    try {
      const blob = await api.download(
        `/organizations/${organizationId}/workspaces/${workspaceId}/documents/${document.id}`,
      );
      const url = URL.createObjectURL(blob);
      const anchor = window.document.createElement("a");
      anchor.href = url;
      anchor.download = document.original_filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Download failed");
    }
  }

  async function deleteDocument(document: DocumentItem) {
    if (!userId || !confirm(`Delete ${document.original_filename}?`)) return;
    setBusy(true);
    setError("");
    try {
      await api.delete(
        `/organizations/${organizationId}/workspaces/${workspaceId}/documents/${document.id}`,
      );
      setScopeOverride(searchScope.filter(id => id !== document.id));
      setDocuments((items) => items.filter((item) => item.id !== document.id));
      setMessages(history => redactUnavailable(history, documents.filter(d => d.id !== document.id)));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to delete document");
    } finally {
      setBusy(false);
    }
  }

  async function createConversation() {
    if (!userId || !organizationId || !workspaceId) return;
    setBusy(true);
    setError("");
    try {
      const conversation = await api.post<Conversation>(
        `/organizations/${organizationId}/workspaces/${workspaceId}/conversations`,
        { title: "New document conversation" },
      );
      setConversations((items) => [conversation, ...items]);
      setResearchMode("auto");
      chooseConversation(conversation.id);
      setScopeOverride(searchScope);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create conversation");
    } finally {
      setBusy(false);
    }
  }

  async function reindexDocument(document: DocumentItem) {
    if (indexingId) return;
    setIndexingId(document.id);
    setError("");
    try {
      await api.post(`/organizations/${organizationId}/workspaces/${workspaceId}/documents/${document.id}/index`, {});
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not re-index this document.");
    } finally {
      setIndexingId(null);
    }
  }

  async function manageConversation(remove: boolean) {
    if (!conversationId || submissionInProgress.current || busy) return;
    if (remove && !confirm("Delete this conversation and its research memory?")) return;
    const id = conversationId;
    const base = `/organizations/${organizationId}/workspaces/${workspaceId}/conversations/${id}`;
    setBusy(true);
    setError("");
    setMemoryNotice("");
    try {
      await api.delete(base + (remove ? "" : "/memory"));
      if (remove) {
        setConversations((items) => items.filter((item) => item.id !== id));
        chooseConversation("");
      } else {
        setMemoryNotice("Research memory cleared for this conversation.");
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to update conversation");
    } finally {
      setBusy(false);
    }
  }

  const retrySubmission = useRef<{ fingerprint: string; id: string; provider?: CloudProvider } | null>(null);

  async function sendQuestion(event: FormEvent) {
    event.preventDefault();
    if (submissionInProgress.current || busy || loadingWorkspace || loadingMessages || !userId || !organizationId || !workspaceId || !conversationId || !question.trim()) return;
    const sentQuestion = question.trim();
    const utc_offset_minutes = -new Date().getTimezoneOffset();
    const submittedDate = effectiveOn || undefined;
    const submittedGraphInference = extractRelationships || undefined;
    if (searchScope.some((id) => !indexedDocuments.some((doc) => doc.id === id))) {
      setError("Remove unavailable documents from your selection before sending.");
      return;
    }
    const plannedMode: ResearchMode = researchMode === "auto"
      ? automaticExecutionMode(sentQuestion, messages.length > 0)
      : researchMode;
    const canUseCloud = researchStatus?.cloud_configured === true
      && (researchStatus.cloud_providers?.length ?? 0) > 0;
    let executionMode: ResearchMode = plannedMode === "agent" && !canUseCloud ? "basic" : plannedMode;
    let allowCloud = executionMode === "agent" && canUseCloud
      && (researchMode === "auto" || cloudConsent);
    if (researchMode === "agent" && !allowCloud) {
      setError("Authorize " + providerName(primaryProvider) + " for this question or choose a local mode.");
      return;
    }
    setCloudConsent(false);
    setEffectiveOn("");
    setExtractRelationships(false);
    setQuestion("");
    const submittedConversation = conversationId;
    const fingerprint = JSON.stringify([conversationId, sentQuestion, researchMode, plannedMode, autoRoute ? routingPreference : primaryProvider,
      [...searchScope].sort(), semanticMemory, submittedDate, submittedGraphInference]);
    const retry = retrySubmission.current?.fingerprint === fingerprint ? retrySubmission.current : null;
    const submissionId = retry?.id ?? crypto.randomUUID();
    let routedProvider = retry?.provider ?? (autoRoute ? undefined : primaryProvider);
    submissionInProgress.current = true;
    setPendingQuestion(sentQuestion);
    setSending(true);
    setError("");
    const correlationId = submissionId;
    setMemoryNotice("");
    setProgress(researchMode === "auto" && plannedMode === "basic"
      ? "Checking selected documents locally…"
      : allowCloud ? "Preparing cloud approval…" : "Searching selected documents locally…");
    try {
      const base = `/organizations/${organizationId}/workspaces/${workspaceId}/conversations/${conversationId}`;
      let plannedSourceIds: string[] | undefined;
      let automaticPlan: AutomaticPlan | undefined;
      let automaticFallback: "provider_unavailable" | "user_declined" | "approval_expired" | undefined;
      let preparedChallenge: AutomaticPlan["approval"];
      const useAutomaticPreflight = researchMode === "auto" && plannedMode === "basic";
      if (allowCloud && autoRoute && !routedProvider) {
        const route = await api.post<{provider: CloudProvider | null}>("/research/route", {
          preference: routingPreference, synthesis: true, graph: !!submittedGraphInference,
        }, correlationId);
        routedProvider = route.provider ?? undefined;
        if (!routedProvider) {
          automaticFallback = "provider_unavailable";
          executionMode = "basic";
          allowCloud = false;
        }
      }
      if (useAutomaticPreflight) {
        automaticPlan = await api.post<AutomaticPlan>(base + "/research-plan", {
          question: sentQuestion,
          request_id: submissionId,
          mode: "auto",
          cloud_providers: routedProvider && canUseCloud ? [routedProvider] : [],
          routing_preference: autoRoute && canUseCloud && !routedProvider ? routingPreference : undefined,
          limit: 5,
          document_ids: searchScope,
          semantic_memory: semanticMemory,
          effective_on: submittedDate, utc_offset_minutes,
          extract_graph_relationships: submittedGraphInference,
          cloud_data_categories: ["question", "document_evidence", "earlier_questions"],
        }, correlationId);
        plannedSourceIds = automaticPlan.source_ids;
        preparedChallenge = automaticPlan.approval;
        if (preparedChallenge) {
          routedProvider = preparedChallenge.provider;
          executionMode = "agent";
          allowCloud = true;
        } else {
          executionMode = "basic";
          allowCloud = false;
          if (!automaticPlan.sufficient) automaticFallback = "provider_unavailable";
        }
      } else if (researchMode === "auto" && plannedMode === "agent" && !canUseCloud) {
        automaticFallback = "provider_unavailable";
      }
      const payload = {
        question: sentQuestion,
        request_id: submissionId,
        mode: executionMode,
        cloud_providers: allowCloud && routedProvider ? [routedProvider] : [],
        limit: 5,
        document_ids: searchScope,
        semantic_memory: allowCloud ? semanticMemory : undefined,
        effective_on: submittedDate, utc_offset_minutes,
        extract_graph_relationships: allowCloud ? submittedGraphInference : undefined,
        cloud_data_categories: allowCloud ? ["question", "document_evidence", "earlier_questions"] : undefined,
        planned_source_ids: plannedSourceIds,
        automatic: researchMode === "auto",
      };
      let approvalId: string | undefined;
      if (allowCloud) {
        if (!routedProvider) throw new Error("No eligible provider.");
        const challenge = preparedChallenge ?? await api.post<{ approval_id: string; expires_at: string; provider?: CloudProvider }>(
          base + "/research-approval", payload, correlationId,
        );
        if (challenge.provider !== routedProvider) throw new Error("The approval provider changed.");
        setProgress("Waiting for cloud approval…");
        const approvedProvider = routedProvider;
        const decision = await new Promise<"approve" | "decline" | "expired">((resolve) => {
          const remaining = Math.max(0, Date.parse(challenge.expires_at) - Date.now());
          const timer = window.setTimeout(() => resolve("expired"), remaining);
          setApproval({
            provider: approvedProvider,
            expiresAt: challenge.expires_at,
            decide: (decision) => {
              window.clearTimeout(timer);
              resolve(decision);
            },
          });
        });
        setApproval(undefined);
        if (decision !== "approve") {
          setQuestion(sentQuestion);
          if (researchMode !== "auto") {
            setEffectiveOn(submittedDate ?? "");
            setExtractRelationships(!!submittedGraphInference);
          }
          if (decision === "decline") {
            await api.delete(base + "/research-approval/" + submissionId, correlationId);
            if (researchMode === "auto") {
              automaticFallback = "user_declined";
              executionMode = "basic";
              allowCloud = false;
            } else {
              setMemoryNotice("Cloud research declined.");
              return;
            }
          } else {
            if (researchMode === "auto") {
              automaticFallback = "approval_expired";
              executionMode = "basic";
              allowCloud = false;
            } else {
              setError("Cloud approval expired. Submit the question again to request fresh approval.");
              return;
            }
          }
        }
        if (decision === "approve") {
          approvalId = challenge.approval_id;
          setProgress(`Researching with ${providerName(routedProvider)}…`);
        }
      }
      const answer = await api.post<ChatMessage>(base + "/chat", {
        ...payload, mode: executionMode, allow_cloud: allowCloud, approval_id: approvalId,
        cloud_providers: allowCloud && routedProvider ? [routedProvider] : [],
        cloud_data_categories: allowCloud ? ["question", "document_evidence", "earlier_questions"] : undefined,
        semantic_memory: allowCloud ? semanticMemory : undefined,
        extract_graph_relationships: allowCloud ? submittedGraphInference : undefined,
        automatic_fallback: automaticFallback,
      }, correlationId);
      retrySubmission.current = null;
      if (conversationIdRef.current !== submittedConversation) return;
      setMessages((items) => items.some((item) => item.id === answer.id || item.position === answer.position) ? items : [
        ...items,
        {
          id: crypto.randomUUID(),
          role: "user",
          content: sentQuestion,
          position: Math.max(answer.position - 1, 0),
          created_at: answer.created_at,
          citations: [],
        },
        answer,
      ]);
      if (allowCloud && (answer.execution_trace?.status === "blocked" ||
          ["timeout", "provider_error"].includes(answer.execution_trace?.outcome ?? ""))) {
        setQuestion(sentQuestion);
        setEffectiveOn(submittedDate ?? "");
        setExtractRelationships(!!submittedGraphInference);
        const alternative = await api.post<{provider: CloudProvider | null}>("/research/route", {
          preference: routingPreference, synthesis: true, graph: !!submittedGraphInference,
        }).catch(() => null);
        if (conversationIdRef.current !== submittedConversation) return;
        const next = alternative?.provider;
        if (next && next !== routedProvider) {
          if (!autoRoute) setSelectedProvider(next);
          setMemoryNotice("Cloud research stopped. " + providerName(next) +
            " is available. Send again to review a new approval. Nothing was sent to this provider.");
        } else {
          setMemoryNotice("Cloud research stopped. No alternative is currently available. Local Search remains available.");
        }
      }
      setScopeOverride(null);
      if (answer.position === 1) {
        const title = [...sentQuestion.replace(/\s+/g, " ")];
        const shortTitle = title.length > 76 ? title.slice(0, 75).join("").trimEnd() + "…" : title.join("");
        setConversations((items) => items.map((item) =>
          item.id === conversationId && item.title === "New document conversation"
            ? { ...item, title: shortTitle } : item));
      }
    } catch (caught) {
      if (conversationIdRef.current !== submittedConversation) return;
      retrySubmission.current = { fingerprint, id: submissionId, provider: routedProvider };
      setQuestion(sentQuestion);
      setEffectiveOn(submittedDate ?? "");
      setExtractRelationships(!!submittedGraphInference);
      setError(caught instanceof Error ? caught.message : "Unable to get answer");
    } finally {
      submissionInProgress.current = false;
      setSending(false);
      setPendingQuestion("");
      setProgress("");
      setApproval(undefined);
    }
  }

  const visibleConversations = conversations.filter((conversation) =>
    conversation.title.toLowerCase().includes(conversationSearch.trim().toLowerCase()),
  );

  function chooseOrganization(id: string) {
    setOrganizationId(id);
    setEffectiveOn(""); setExtractRelationships(false); setRefreshError(false);
    setMemoryNotice("");
    setSemanticMemory(false);
    setCloudConsent(false);
    setLoadingWorkspace(Boolean(id));
    setWorkspaces([]);
    setWorkspaceId("");
    setDocuments([]);
    setConversations([]);
    setConversationId("");
    setMessages([]);
    setScopeOverride(null);
    setQuestion("");
    setLoadingMessages(false);
    setLoadedWorkspaceKey("");



    setConversationSearch("");
    setError("");
  }

  function chooseWorkspace(id: string) {
    setWorkspaceId(id);
    setEffectiveOn(""); setExtractRelationships(false); setRefreshError(false);
    setMemoryNotice("");
    setSemanticMemory(false);
    setCloudConsent(false);
    setLoadingWorkspace(Boolean(id));
    setDocuments([]);
    setConversations([]);
    setConversationId("");
    setMessages([]);
    setScopeOverride(null);
    setQuestion("");
    setLoadingMessages(false);
    setLoadedWorkspaceKey("");



    setConversationSearch("");
    setError("");
  }

  function chooseConversation(id: string) {
    if (id === conversationId) return;
    setCloudConsent(false);
    setSemanticMemory(false);
    setMemoryNotice("");
    setError("");
    conversationIdRef.current = id;
    setConversationId(id);
    setLoadingMessages(Boolean(id));
    setMessages([]);
    setScopeOverride(null);
    setQuestion("");
  }

  if (authLoading || !userId) {
    return <main className="bootScreen"><div className="brandMark">D</div><p>Loading workspace…</p></main>;
  }


  const activeWorkspace = workspaces.find((item) => item.id === workspaceId);
  const inheritedScope = messages.findLast((message) => message.role === "assistant")?.document_ids;
  const searchScope = scopeOverride ?? inheritedScope ?? [];
  const indexedDocuments = documents.filter((document) => document.status === "completed");
  const scopeDisabled = loadingWorkspace || loadingMessages || sending || busy;
  const composerDisabled = !conversationId || scopeDisabled;
  const graphScope = scopeOverride ?? inheritedScope ?? indexedDocuments.map(doc => doc.id);
  function changeScope(ids: string[]) {
    setScopeOverride(ids);
    setCloudConsent(false);
  }

  const path = "/organizations/" + organizationId + "/workspaces/" + workspaceId;
  const ready = loadedWorkspaceKey === workspaceKey && !!activeWorkspace;
  function save(item: DocumentItem) {
    if (item.workspace_id !== workspaceId || item.organization_id !== organizationId) return;
    setDocuments(items => items.some(d => d.id === item.id)
      ? items.map(d => d.id === item.id ? item : d) : [item,...items]);
  }

  return (
    <main className="studio">
      <aside className="rail">
        <div className="logo"><span className="brandMark">D</span>DocuMind</div>
        <nav aria-label="Workspace navigation">
          {(["documents","chat","graph"] as const).map(key =>
            <button key={key} disabled={busy || sending} aria-pressed={tab === key} onClick={() => setTab(key)}>
              <Icon name={key === "documents" ? "library" : key}/>
              {key === "documents" ? "Documents" : key === "chat" ? "AI Assistant" : "Knowledge Graph"}
            </button>)}
        </nav>
        <button className="manage" disabled={busy || sending} onClick={() => setTab("settings")}>+ Manage workspaces</button>
        <div className="tenantSection">
          <label>Organization
            <select value={organizationId} disabled={busy || sending} onChange={(event) => chooseOrganization(event.target.value)}>
              <option value="">Select organization</option>
              {organizations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <label>Workspace
            <select value={workspaceId} disabled={busy || sending || !organizationId} onChange={(event) => chooseWorkspace(event.target.value)}>
              <option value="">Select workspace</option>
              {workspaces.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
        </div>
        <div className="sidebarUser">
          <span className="avatar">{user?.display_name?.[0]?.toUpperCase() ?? "U"}</span>
          <div><strong>{user?.display_name}</strong><small>{user?.email}</small><Link href="/account">Account settings</Link></div>
          <button disabled={sending || busy} onClick={() => {
            logout().then(() => router.replace("/login")).catch(() => {
              setError("Unable to sign out. Try again.");
            });
          }} aria-label="Sign out" title="Sign out"><Icon name="logout"/></button>
        </div>

      </aside>
      <section className="stage">
        <header className="crumb"><Icon name="library"/><h1>{activeWorkspace?.name ?? "Workspace setup"}</h1></header>
        {error && <div className="workspaceError" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}>×</button></div>}
        {refreshError && <p role="alert">Document refresh failed. Showing the last successful update. Retrying…</p>}
        {loadingWorkspace ? <p role="status">Loading workspace…</p> :
          tab === "settings" || !activeWorkspace ? <div className="settings">
              <section className="panel compactPanel">
                <h3>Create organization</h3>
                <form onSubmit={createOrganization} className="compactForm">
                  <input value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} aria-label="Organization name" placeholder="Organization name" required />
                  <input value={organizationSlug} onChange={(event) => setOrganizationSlug(event.target.value)} aria-label="organization-slug" placeholder="organization-slug" pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$" required />
                  <button className="secondaryButton" disabled={busy || sending}>Create organization</button>
                </form>
              </section>
              <section className="panel compactPanel">
                <h3>Create workspace</h3>
                <form onSubmit={createWorkspace} className="compactForm">
                  <input value={workspaceName} onChange={(event) => setWorkspaceName(event.target.value)} aria-label="Workspace name" placeholder="Workspace name" required />
                  <input value={workspaceSlug} onChange={(event) => setWorkspaceSlug(event.target.value)} aria-label="workspace-slug" placeholder="workspace-slug" pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$" required />
                  <button className="secondaryButton" disabled={busy || sending || !organizationId}>Create workspace</button>
                </form>
              </section>

          </div> : !ready ? <button className="quiet" onClick={() => window.location.reload()}>Retry loading workspace</button> :
          tab === "graph" ? <Graph key={workspaceKey} path={path} documents={indexedDocuments} selected={graphScope} onChange={changeScope} disabled={scopeDisabled}/> :
          tab === "documents" ? <Library key={workspaceKey} path={path} busy={busy} setBusy={setBusy}
            documents={documents} save={save} download={downloadDocument} remove={deleteDocument}
            indexing={indexingId} reindex={researchStatus?.semantic_configured ? reindexDocument : undefined}
            selected={searchScope.filter(id => indexedDocuments.some(d => d.id === id))}
            select={changeScope}
            ask={() => {setTab("chat"); if (!conversationId) void createConversation();}}/> : (
          <div className="chatLayout">
            <aside className="conversationRail">
              <div className="panelHeader"><h2>Conversations</h2></div>
              <button className="secondaryButton fullButton" onClick={() => createConversation()} disabled={busy || sending || !workspaceId}>+ New conversation</button>
              <select className="mobileHistory" aria-label="Conversation history" value={conversationId} disabled={busy || sending || loadingWorkspace || !conversations.length} onChange={(event) => chooseConversation(event.target.value)}>
                {!conversationId && <option value="">Conversation history</option>}
                {conversations.map((item) => <option key={item.id} value={item.id}>{item.title} · {new Date(item.created_at).toLocaleDateString()}</option>)}
              </select>
              <input
                className="searchInput conversationSearch"
                type="search"
                aria-label="Search conversations"
                placeholder="Search history"
                value={conversationSearch}
                onChange={(event) => setConversationSearch(event.target.value)}
              />
              <div className="conversationList">
                {loadingWorkspace ? <p className="mutedState">Loading history…</p> : visibleConversations.map((conversation) => (
                  <button key={conversation.id} className={conversation.id === conversationId ? "active" : ""} disabled={busy || sending} aria-current={conversation.id === conversationId ? "page" : undefined} onClick={() => chooseConversation(conversation.id)}>
                    <strong>{conversation.title}</strong><small>{new Date(conversation.created_at).toLocaleDateString()}</small>
                  </button>
                ))}
                {!loadingWorkspace && conversations.length === 0 && <p className="mutedState">No conversations yet.</p>}
                {!loadingWorkspace && conversations.length > 0 && visibleConversations.length === 0 && <p className="mutedState">No matching conversations.</p>}
              </div>
            </aside>
            <section className="chatPanel">
              <header className="chatToolbar">
                <h2>AI Assistant</h2>
                <ScopePicker documents={indexedDocuments} selected={searchScope} onChange={changeScope} disabled={scopeDisabled} />
              </header>
              <details className="researchOptions">
                <summary>Research options · {researchMode === "auto" ? "Automatic" : researchMode === "basic" ? "Local Search" : researchMode === "semantic" ? "Semantic" : providerName(primaryProvider)} {effectiveOn}</summary>
                <div className="researchControls">
                <label>Mode{" "}
                  <select aria-label="Mode" value={researchMode} disabled={sending} onChange={(event) => {
                    setResearchMode(event.target.value as ResearchMode);
                    setCloudConsent(false);
                  }}>
                    <option value="auto">Automatic</option>
                    <option value="basic">Local Search</option>
                    <option value="semantic" disabled={!researchStatus?.semantic_configured}>Semantic search</option>
                    <option value="agent" disabled={!researchStatus?.cloud_configured}>Agentic Research</option>
                  </select>
                </label>
                <label>Policy effective on <input type="date" value={effectiveOn} disabled={sending}
                  onChange={(event) => { setEffectiveOn(event.target.value); setCloudConsent(false); }} /></label>
                {(researchMode === "agent" || researchMode === "auto") && researchStatus?.cloud_configured && (
                  <>
                  <label>Provider{" "}
                    <select value={autoRoute ? "auto" : primaryProvider} disabled={sending} onChange={(event) => {
                      setSelectedProvider(event.target.value === "auto" ? undefined : event.target.value as CloudProvider);
                      setCloudConsent(false);
                    }}>
                      {researchMode === "auto" && <option value="auto">Automatic</option>}
                      {researchStatus.cloud_providers?.map((provider) =>
                        <option key={provider} value={provider}>{providerName(provider)}</option>)}
                    </select>
                  </label>
                  {autoRoute && <label>Preference{" "}
                    <select value={routingPreference} disabled={sending} onChange={event => setRoutingPreference(event.target.value)}>
                      <option value="balanced">Balanced</option>
                      <option value="cost">Lower cost</option>
                      <option value="latency">Faster response</option>
                    </select>
                  </label>}
                  {researchMode === "agent" ? (
                    <label><input type="checkbox" checked={cloudConsent} disabled={sending}
                      onChange={(event) => setCloudConsent(event.target.checked)} />
                      Allow {providerName(primaryProvider)} to receive this question, relevant earlier questions from this selection, and selected excerpts for this request.
                    </label>
                  ) : <small>Automatic will request approval before sending complex research to {autoRoute ? "a named provider" : providerName(primaryProvider)}.</small>}
                  </>
                )}
                {researchStatus?.cloud_configured && researchStatus.graph_inference_configured &&
                  (researchMode === "agent" || researchMode === "auto") && (
                  <label><input type="checkbox" checked={extractRelationships} disabled={sending}
                    onChange={(event) => { setExtractRelationships(event.target.checked); setCloudConsent(false); }} />
                    Allow the approved provider to propose inferred relationships for this request
                  </label>
                )}
                {researchStatus?.semantic_memory_configured && (researchMode === "agent" || researchMode === "auto") && (
                  <label><input type="checkbox" checked={semanticMemory} disabled={composerDisabled}
                    onChange={(event) => { setSemanticMemory(event.target.checked); setCloudConsent(false); }} />
                    Use long-term semantic memory for this request
                  </label>
                )}
                <button type="button" className="secondaryButton" disabled={composerDisabled}
                  onClick={() => manageConversation(false)}>Clear research memory</button>
                <button type="button" className="secondaryButton" disabled={composerDisabled}
                  onClick={() => manageConversation(true)}>Delete conversation</button>
                {memoryNotice && <small role="status">{memoryNotice}</small>}
                {researchStatus && !researchStatus.cloud_configured && <small>Cloud research unavailable</small>}
                </div>
              </details>
              <div className="chatMessages" ref={messagesPaneRef}>
                {loadingMessages || loadingWorkspace ? (
                  <div className="chatEmpty" role="status"><span className="loadingSpinner" /><h2>{loadingWorkspace ? "Loading workspace" : "Restoring conversation"}</h2><p>Loading saved messages and sources…</p></div>
                ) : messages.length === 0 && !sending ? (
                  <div className="chatEmpty">
                    <span className="brandMark">D</span>
                    <h2>{conversationId ? "Ask your documents" : "Start a conversation"}</h2>
                    <p>{!conversationId ? "Create a conversation or open one from history." : !documents.length ? "Upload a document to ask questions about it." : "Select the documents you want to search."}</p>
                    {conversationId && searchScope.length > 0 && (
                      <div className="promptSuggestions">
                        {(searchScope.length === 1 ? ["Summarize this document", "What are the main points?"] : ["What do the selected documents cover?"]).map((prompt) => (
                          <button key={prompt} type="button" onClick={() => setQuestion(prompt)}>{prompt}</button>
                        ))}
                      </div>
                    )}
                    {!conversationId && <button className="primaryButton emptyAction" onClick={() => createConversation()} disabled={busy || !workspaceId}>Create conversation</button>}
                    {conversationId && !documents.length && <button className="secondaryButton emptyAction" onClick={() => setTab("documents")}>Open documents</button>}
                  </div>
                ) : messages.map((message) => <ChatTurn key={message.id} message={message} documents={documents} />)}
                {sending && <>
                  <article className="chatMessage user" aria-label="Your question"><p>{pendingQuestion}</p></article>
                  <div className="thinkingIndicator" role="status">
                    {!approval && <span className="loadingSpinner small" />}{progress}
                  </div>
                  {approval && (
                    <section aria-label="Cloud approval" className="researchControls">
                      <p>Allow {providerName(approval.provider)} to receive this question, relevant earlier
                        questions from the selection, and selected excerpts for this request?</p>
                      <p>Check your account plan before approving. Provider charges may apply. Approval covers only {providerName(approval.provider)}.</p>
                      <p>Expires at {new Date(approval.expiresAt).toLocaleTimeString()}.</p>
                      <button className="primaryButton" onClick={() => approval.decide("approve")}>Approve research</button>
                      <button className="secondaryButton" onClick={() => approval.decide("decline")}>Decline research</button>
                    </section>
                  )}
                </>}
              </div>
              <form className="chatComposer" ref={composerFormRef} onSubmit={sendQuestion}>
                <textarea
                  value={question}
                  onChange={(event) => { setQuestion(event.target.value); setCloudConsent(false); }}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                      event.preventDefault();
                      composerFormRef.current?.requestSubmit();
                    }
                  }}
                  placeholder={conversationId ? "Ask a question about your documents…" : "Create a conversation to begin…"}
                  aria-label="Ask your documents"
                  rows={2}
                  maxLength={4000}
                  disabled={composerDisabled}
                />
                <button className="sendButton" disabled={composerDisabled || !question.trim()} title="Send question" aria-label="Send question">{sending ? <span className="loadingSpinner small" /> : "↑"}</button>
              </form>
            </section>
          </div>
        )}
      </section>
    </main>
  );
}

"use client";

import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { automaticExecutionMode } from "@/lib/automatic-research";
import { ChatTurn, ScopePicker } from "./chat";
import { DocumentPolicy } from "./document-policy";
import { LocalSearch } from "./local-search";
import { useAuth } from "@/lib/auth";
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

type Tab = "documents" | "chat";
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
  const [uploadFile, setUploadFile] = useState<File | null>(null);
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
  const primaryProvider = selectedProvider ?? researchStatus?.cloud_providers?.[0] ?? "gemini";
  const submissionInProgress = useRef(false);
  const [indexingId, setIndexingId] = useState<string | null>(null);
  const [loadingWorkspace, setLoadingWorkspace] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [loadedWorkspaceKey, setLoadedWorkspaceKey] = useState("");
  const [documentSearch, setDocumentSearch] = useState("");
  const [conversationSearch, setConversationSearch] = useState("");
  const [fileInputKey, setFileInputKey] = useState(0);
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
    document.status === "uploaded" || document.status === "processing",
  );
  useEffect(() => {
    if (!organizationId || !workspaceId || !indexingPending || busy) return;
    let active = true;
    let timer: number;
    const poll = async () => {
      try {
        const items = await api.get<DocumentItem[]>(
          "/organizations/" + organizationId + "/workspaces/" + workspaceId + "/documents",
        );
        if (active) setDocuments(items);
      } finally {
        if (active) timer = window.setTimeout(() => { void poll().catch(() => {}); }, 2500);
      }
    };
    timer = window.setTimeout(() => { void poll().catch(() => {}); }, 2500);
    return () => { active = false; window.clearTimeout(timer); };
  }, [organizationId, workspaceId, indexingPending, busy]);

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
      setLoadingWorkspace(false);
      setLoadingMessages(false);
      setLoadedWorkspaceKey("");
      setUploadFile(null);
      setFileInputKey((current) => current + 1);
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
            setLoadingWorkspace(Boolean(selection.organizationId));
          }
          if (typeof selection.workspaceId === "string") {
            setWorkspaceId(selection.workspaceId);
          }
          if (typeof selection.conversationId === "string") {
            setConversationId(selection.conversationId);
          }
          if (selection.tab === "documents" || selection.tab === "chat") {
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
          setError("");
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
      setWorkspaceName("");
      setWorkspaceSlug("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create workspace");
    } finally {
      setBusy(false);
    }
  }

  async function uploadDocument(event: FormEvent) {
    event.preventDefault();
    if (!userId || !organizationId || !workspaceId || !uploadFile) return;
    setBusy(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", uploadFile);
      await api.post<DocumentItem>(
        `/organizations/${organizationId}/workspaces/${workspaceId}/documents`,
        form,
      );
      setUploadFile(null);
      setFileInputKey((current) => current + 1);
      const items = await api.get<DocumentItem[]>(
        `/organizations/${organizationId}/workspaces/${workspaceId}/documents`,
      );
      setDocuments(items);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Upload failed");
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
      setDocuments((items) => items.filter((item) => item.id !== document.id));
      setMessages((items) => items.map((item) =>
        item.role === "assistant" && (item.document_ids?.includes(document.id) ||
          item.citations.some((citation) => citation.document_id === document.id))
          ? { ...item, content: "This answer used evidence that is no longer available.",
            citations: [], execution_trace: null, execution_details: [], research_steps: [],
            research_notice: null, research_mode: null, cloud_requests: null }
          : item));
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

  const retrySubmission = useRef<{ fingerprint: string; id: string } | null>(null);

  async function sendQuestion(event: FormEvent) {
    event.preventDefault();
    if (submissionInProgress.current || busy || loadingWorkspace || loadingMessages || !userId || !organizationId || !workspaceId || !conversationId || !question.trim()) return;
    const sentQuestion = question.trim();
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
    const fingerprint = JSON.stringify([conversationId, sentQuestion, researchMode, plannedMode, primaryProvider,
      [...searchScope].sort(), semanticMemory, submittedDate, submittedGraphInference]);
    const submissionId = retrySubmission.current?.fingerprint === fingerprint
      ? retrySubmission.current.id : crypto.randomUUID();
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
      if (useAutomaticPreflight) {
        const selectedProviderAvailable = researchStatus?.cloud_providers?.includes(primaryProvider) === true;
        automaticPlan = await api.post<AutomaticPlan>(base + "/research-plan", {
          question: sentQuestion,
          request_id: submissionId,
          mode: "auto",
          cloud_providers: selectedProviderAvailable ? [primaryProvider] : [],
          limit: 5,
          document_ids: searchScope,
          semantic_memory: semanticMemory,
          effective_on: submittedDate,
          extract_graph_relationships: submittedGraphInference,
          cloud_data_categories: ["question", "document_evidence", "earlier_questions"],
        }, correlationId);
        plannedSourceIds = automaticPlan.source_ids;
        preparedChallenge = automaticPlan.approval;
        if (preparedChallenge) {
          executionMode = "agent";
          allowCloud = true;
        } else {
          executionMode = "basic";
          allowCloud = false;
          if (!automaticPlan.sufficient && !selectedProviderAvailable) automaticFallback = "provider_unavailable";
        }
      } else if (researchMode === "auto" && plannedMode === "agent" && !canUseCloud) {
        automaticFallback = "provider_unavailable";
      }
      const payload = {
        question: sentQuestion,
        request_id: submissionId,
        mode: executionMode,
        cloud_providers: allowCloud ? [primaryProvider] : [],
        limit: 5,
        document_ids: searchScope,
        semantic_memory: allowCloud ? semanticMemory : undefined,
        effective_on: submittedDate,
        extract_graph_relationships: allowCloud ? submittedGraphInference : undefined,
        cloud_data_categories: allowCloud ? ["question", "document_evidence", "earlier_questions"] : undefined,
        planned_source_ids: plannedSourceIds,
        automatic: researchMode === "auto",
      };
      let approvalId: string | undefined;
      if (allowCloud) {
        const challenge = preparedChallenge ?? await api.post<{ approval_id: string; expires_at: string; provider?: CloudProvider }>(
          base + "/research-approval", payload, correlationId,
        );
        setProgress("Waiting for cloud approval…");
        const decision = await new Promise<"approve" | "decline" | "expired">((resolve) => {
          const remaining = Math.max(0, Date.parse(challenge.expires_at) - Date.now());
          const timer = window.setTimeout(() => resolve("expired"), remaining);
          setApproval({
            provider: primaryProvider,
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
          setProgress(`Researching with ${providerName(primaryProvider)}…`);
        }
      }
      const answer = await api.post<ChatMessage>(base + "/chat", {
        ...payload, mode: executionMode, allow_cloud: allowCloud, approval_id: approvalId,
        cloud_providers: allowCloud ? [primaryProvider] : [],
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
      retrySubmission.current = { fingerprint, id: submissionId };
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

  const visibleDocuments = documents.filter((document) =>
    document.original_filename.toLowerCase().includes(documentSearch.trim().toLowerCase()),
  );
  const visibleConversations = conversations.filter((conversation) =>
    conversation.title.toLowerCase().includes(conversationSearch.trim().toLowerCase()),
  );

  function chooseOrganization(id: string) {
    setOrganizationId(id);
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
    setUploadFile(null);
    setFileInputKey((current) => current + 1);
    setDocumentSearch("");
    setConversationSearch("");
    setError("");
  }

  function chooseWorkspace(id: string) {
    setWorkspaceId(id);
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
    setUploadFile(null);
    setFileInputKey((current) => current + 1);
    setDocumentSearch("");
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

  const activeOrganization = organizations.find((item) => item.id === organizationId);
  const activeWorkspace = workspaces.find((item) => item.id === workspaceId);
  const inheritedScope = messages.findLast((message) => message.role === "assistant")?.document_ids ?? [];
  const searchScope = scopeOverride ?? inheritedScope;
  const indexedDocuments = documents.filter((document) => document.status === "completed");
  const composerDisabled = !conversationId || loadingWorkspace || loadingMessages || sending || busy;

  return (
    <main className="workspaceShell">
      <aside className="sidebar">
        <div className="sidebarBrand"><span className="brandMark">D</span><strong>DocuMind</strong></div>
        <nav className="sideNav" aria-label="Workspace navigation">
          <button className={tab === "documents" ? "active" : ""} aria-pressed={tab === "documents"} onClick={() => setTab("documents")}><span>◫</span>Documents</button>
          <button className={tab === "chat" ? "active" : ""} aria-pressed={tab === "chat"} onClick={() => setTab("chat")}><span>✦</span>AI Assistant</button>
        </nav>
        <div className="tenantSection">
          <label>Organization
            <select value={organizationId} disabled={busy || sending} onChange={(event) => chooseOrganization(event.target.value)}>
              <option value="">Select organization</option>
              {organizations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <label>Workspace
            <select value={workspaceId} disabled={busy || sending} onChange={(event) => chooseWorkspace(event.target.value)}>
              <option value="">Select workspace</option>
              {workspaces.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
        </div>
        <div className="sidebarUser">
          <span className="avatar">{user?.display_name?.[0]?.toUpperCase() ?? "U"}</span>
          <div><strong>{user?.display_name}</strong><small>{user?.email}</small></div>
          <button disabled={sending || busy} onClick={() => {
            logout().then(() => router.replace("/login")).catch(() => {
              setError("Unable to sign out. Try again.");
            });
          }} title="Sign out">↪</button>
        </div>
      </aside>

      <section className="workspaceMain">
        <header className="topbar">
          <div>
            <p>{activeOrganization?.name ?? "Organization"}</p>
            <h1>{activeWorkspace?.name ?? "Select a workspace"}</h1>
          </div>
          <div className="mobileTenantControls">
            <label>
              Organization
              <select value={organizationId} disabled={busy || sending} onChange={(event) => chooseOrganization(event.target.value)}>
                <option value="">Select organization</option>
                {organizations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>
            <label>
              Workspace
              <select value={workspaceId} disabled={busy || sending} onChange={(event) => chooseWorkspace(event.target.value)}>
                <option value="">Select workspace</option>
                {workspaces.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>
          </div>
        </header>

        {error && <div className="workspaceError" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}>×</button></div>}

        {tab === "documents" ? (
          <div className="contentGrid">
            <section className="panel documentPanel">
              <div className="panelHeader">
                <div><p className="eyebrow">Library</p><h2>Documents</h2></div>
                <div className="documentTools">
                  <input
                    className="searchInput"
                    type="search"
                    aria-label="Search documents"
                    placeholder="Search files"
                    value={documentSearch}
                    onChange={(event) => setDocumentSearch(event.target.value)}
                  />
                  <span className="countBadge">{documents.length}</span>
                </div>
              </div>
              {loadingWorkspace ? (
                <div className="loadingState" role="status">Loading workspace…</div>
              ) : !activeWorkspace ? (
                <div className="emptyState"><div className="emptyIcon">D</div><h3>Select a workspace</h3><p>Choose an organization and workspace to view its documents.</p></div>
              ) : documents.length === 0 ? (
                <div className="emptyState"><div className="emptyIcon">PDF</div><h3>No documents yet</h3><p>Upload your first PDF, DOCX, XLSX, CSV, or PPTX file.</p></div>
              ) : visibleDocuments.length === 0 ? (
                <div className="loadingState">No files match “{documentSearch}”.</div>
              ) : (
                <div className="documentList">
                  {visibleDocuments.map((document) => (
                    <article className={`documentRow${researchStatus?.semantic_configured && document.status === "completed" ? " withReindex" : ""}`} key={document.id}>
                      <div className="fileIcon">{document.original_filename.split(".").pop()?.toUpperCase().slice(0, 4)}</div>
                      <div className="fileInfo"><strong title={document.original_filename}>{document.original_filename}</strong><small>{(document.byte_size / 1024).toFixed(1)} KB</small></div>
                      <span className={`statusBadge status-${document.status}`} title={document.processing_note ?? undefined}>
                        {indexingId === document.id ? "Indexing" : document.processing_note ? "OCR required" : document.status}
                      </span>
                      {researchStatus?.semantic_configured && document.status === "completed" && (
                        <button className="iconButton" type="button" disabled={indexingId !== null}
                          onClick={() => reindexDocument(document)} aria-label={`Re-index ${document.original_filename}`} title="Re-index">?</button>
                      )}
                      <button className="iconButton" onClick={() => downloadDocument(document)} title="Download" aria-label={`Download ${document.original_filename}`}>↓</button>
                      <button className="iconButton danger" disabled={busy || sending} onClick={() => deleteDocument(document)} title="Delete" aria-label={`Delete ${document.original_filename}`}>×</button>
                    </article>
                  ))}
                </div>
              )}
            </section>
            <aside className="rightColumn">
              {activeWorkspace && (
                <LocalSearch key={workspaceKey}
                  path={"/organizations/" + organizationId + "/workspaces/" + workspaceId}
                  documents={documents} />
              )}
              {activeWorkspace && documents.length > 0 && (
                <DocumentPolicy key={workspaceKey}
                  path={`/organizations/${organizationId}/workspaces/${workspaceId}`}
                  documents={documents}
                  onSaved={(saved) => setDocuments((items) => items.map((item) => item.id === saved.id ? saved : item))} />
              )}
              <section className="panel compactPanel">
                <h3>Upload document</h3>
                <form onSubmit={uploadDocument} className="compactForm">
                  <label className="filePicker"><input key={fileInputKey} type="file" accept=".pdf,.docx,.txt,.xlsx,.csv,.pptx" onChange={(event: ChangeEvent<HTMLInputElement>) => setUploadFile(event.target.files?.[0] ?? null)} /><span>{uploadFile?.name ?? "Choose a file"}</span></label>
                  <button className="primaryButton" disabled={!uploadFile || busy || !workspaceId}>{busy ? "Uploading…" : "Upload"}</button>
                </form>
              </section>
              <section className="panel compactPanel">
                <h3>Create organization</h3>
                <form onSubmit={createOrganization} className="compactForm">
                  <input value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} placeholder="Organization name" required />
                  <input value={organizationSlug} onChange={(event) => setOrganizationSlug(event.target.value)} placeholder="organization-slug" pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$" required />
                  <button className="secondaryButton" disabled={busy || sending}>Create organization</button>
                </form>
              </section>
              <section className="panel compactPanel">
                <h3>Create workspace</h3>
                <form onSubmit={createWorkspace} className="compactForm">
                  <input value={workspaceName} onChange={(event) => setWorkspaceName(event.target.value)} placeholder="Workspace name" required />
                  <input value={workspaceSlug} onChange={(event) => setWorkspaceSlug(event.target.value)} placeholder="workspace-slug" pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$" required />
                  <button className="secondaryButton" disabled={busy || sending || !organizationId}>Create workspace</button>
                </form>
              </section>
            </aside>
          </div>
        ) : (
          <div className="chatLayout">
            <aside className="conversationRail">
              <div className="panelHeader"><h2>Conversations</h2></div>
              <button className="secondaryButton fullButton" onClick={createConversation} disabled={busy || sending || !workspaceId}>+ New conversation</button>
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
                <h2>Document chat</h2>
                <ScopePicker documents={indexedDocuments} selected={searchScope} onChange={(scope) => { setScopeOverride(scope); setCloudConsent(false); }} disabled={composerDisabled} />
              </header>
              <details className="researchOptions">
                <summary>Research options</summary>
                <div className="researchControls">
                <label>Mode{" "}
                  <select value={researchMode} disabled={sending} onChange={(event) => {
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
                    <select value={primaryProvider} disabled={sending} onChange={(event) => {
                      setSelectedProvider(event.target.value as CloudProvider);
                      setCloudConsent(false);
                    }}>
                      {researchStatus.cloud_providers?.map((provider) =>
                        <option key={provider} value={provider}>{providerName(provider)}</option>)}
                    </select>
                  </label>
                  {researchMode === "agent" ? (
                    <label><input type="checkbox" checked={cloudConsent} disabled={sending}
                      onChange={(event) => setCloudConsent(event.target.checked)} />
                      Allow {providerName(primaryProvider)} to receive this question, relevant earlier questions from this selection, and selected excerpts for this request.
                    </label>
                  ) : <small>Automatic will request approval before sending complex research to {providerName(primaryProvider)}.</small>}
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
                    {!conversationId && <button className="primaryButton emptyAction" onClick={createConversation} disabled={busy || !workspaceId}>Create conversation</button>}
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

"use client";

import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { ChatTurn, ScopePicker } from "./chat";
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
type CloudProvider = "groq" | "gemini";
type ResearchStatus = { semantic_configured: boolean; cloud_configured: boolean; cloud_providers?: CloudProvider[] };
const providerName = (provider: CloudProvider) => provider === "groq" ? "Groq" : "Gemini";

type Tab = "documents" | "chat";
type ResearchReview = {
  id: string;
  kind: string;
  status: string;
  state: {
    input: { conversation_id: string; question: string };
    clarification?: string | null;
    offered_providers?: CloudProvider[];
  };
};

function isWaiting(review: ResearchReview) {
  return ["waiting_approval", "awaiting_clarification", "awaiting_cloud_consent"].includes(review.status);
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
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [researchMode, setResearchMode] = useState<ResearchMode>("auto");
  const [cloudConsent, setCloudConsent] = useState(false);
  const [fallbackConsentId, setFallbackConsentId] = useState<string | null>(null);
  const [reviewFirst, setReviewFirst] = useState(false);
  const [review, setReview] = useState<ResearchReview | null>(null);
  const workflowPath = organizationId && workspaceId
    ? "/organizations/" + organizationId + "/workspaces/" + workspaceId + "/workflows"
    : "";
  const [researchStatus, setResearchStatus] = useState<ResearchStatus>();
  const cloudAvailable = researchStatus?.cloud_configured === true;
  const activeReview = cloudAvailable && review?.state.input.conversation_id === conversationId ? review : null;
  useEffect(() => {
    if (!cloudAvailable || !workflowPath || !conversationId) return;
    let active = true;
    api.get<ResearchReview[]>(workflowPath).then((runs) => {
      if (!active) return;
      const pending = runs.find((run) =>
        run.kind === "research" && isWaiting(run) && run.state.input.conversation_id === conversationId,
      );
      if (pending) setReview((current) => current?.id === pending.id ? current : pending);
    }).catch(() => {});
    return () => { active = false; };
  }, [cloudAvailable, workflowPath, conversationId]);
  const primaryProvider = researchStatus?.cloud_providers?.[0] ?? "gemini";
  const offeredProviders: CloudProvider[] = activeReview?.state.offered_providers ?? ["gemini"];
  const consentPrimary = offeredProviders[0] ?? "gemini";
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
  useEffect(() => {
    if (activeReview?.status !== "awaiting_cloud_consent") return;
    messagesPaneRef.current?.lastElementChild?.scrollIntoView({ block: "nearest" });
  }, [activeReview]);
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
    if (!organizationId || !workspaceId || !indexingPending) return;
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
  }, [organizationId, workspaceId, indexingPending]);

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
  }, [loadingMessages, messages, sending]);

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
      setConversationId(conversation.id);
      setScopeOverride(null);
      setQuestion("");
      setLoadingMessages(true);
      setMessages([]);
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

  async function sendQuestion(event: FormEvent) {
    event.preventDefault();
    if (sending || loadingMessages || activeReview || !userId || !organizationId || !workspaceId || !conversationId || !question.trim()) return;
    const sentQuestion = question.trim();
    const allowCloud = researchStatus?.cloud_configured === true && cloudConsent && researchMode === "agent";
    if (researchMode === "agent" && !allowCloud && !reviewFirst) {
      setError("Authorize " + providerName(primaryProvider) + " for this question or choose a local mode.");
      return;
    }
    setCloudConsent(false);
    setQuestion("");
    setPendingQuestion(sentQuestion);
    setSending(true);
    setError("");
    try {
      if (researchMode === "agent" && reviewFirst) {
        const pending = await api.post<ResearchReview>(workflowPath, {
          kind: "research",
          input: {
            conversation_id: conversationId,
            question: sentQuestion,
            mode: researchMode,
            ...(scopeOverride !== null && { document_ids: scopeOverride }),
          },
        });
        setReview(pending);
        return;
      }
      const answer = await api.post<ChatMessage | { workflow: ResearchReview }>(
        `/organizations/${organizationId}/workspaces/${workspaceId}/conversations/${conversationId}/chat`,
        {
          question: sentQuestion,
          mode: researchMode,
          allow_cloud: allowCloud,
          cloud_providers: allowCloud ? [primaryProvider] : [],
          offer_cloud_consent: researchMode === "auto",
          limit: 5,
          ...(scopeOverride !== null && { document_ids: scopeOverride }),
        },
      );
      if ("workflow" in answer) {
        setReview(answer.workflow);
        return;
      }
      setMessages((items) => [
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
      setQuestion(sentQuestion);
      setError(caught instanceof Error ? caught.message : "Unable to get answer");
    } finally {
      setSending(false);
      setPendingQuestion("");
    }
  }

  async function respondToReview(action: "clarify" | "approve" | "cancel" | "cloud" | "local") {
    if (!activeReview || sending) return;
    setSending(true);
    setPendingQuestion(question.trim() || activeReview.state.input.question);
    setError("");
    try {
      const updated = await api.post<ResearchReview>(workflowPath + "/" + activeReview.id + "/resume", {
        ...(action === "approve" && { approved: true, allow_cloud: cloudConsent, cloud_providers: cloudConsent ? [primaryProvider] : [] }),
        ...((action === "cloud" || action === "local") && {
          approved: true, allow_cloud: action === "cloud",
          cloud_providers: action === "cloud"
            ? (fallbackConsentId === activeReview.id ? offeredProviders : [consentPrimary]) : [],
        }),
        ...(action === "cancel" && { approved: false }),
        ...(action === "clarify" && question.trim() && { question: question.trim() }),
        ...(action === "clarify" && scopeOverride !== null && { document_ids: scopeOverride }),
      });
      setReview(isWaiting(updated) ? updated : null);
      setFallbackConsentId(null);
      setCloudConsent(false);
      setQuestion("");
      setScopeOverride(null);
      if (updated.status === "completed") {
        const base = "/organizations/" + organizationId + "/workspaces/" + workspaceId + "/conversations";
        const [history, items] = await Promise.all([
          api.get<ChatMessage[]>(base + "/" + conversationId + "/messages"),
          api.get<Conversation[]>(base),
        ]);
        setMessages(history);
        setConversations(items);
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to update research review");
    } finally {
      setSending(false);
      setPendingQuestion("");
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
  const composerDisabled = !conversationId || loadingWorkspace || loadingMessages || sending;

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
          <button onClick={() => {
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
                      <button className="iconButton danger" onClick={() => deleteDocument(document)} title="Delete" aria-label={`Delete ${document.original_filename}`}>×</button>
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
              <select className="mobileHistory" aria-label="Conversation history" value={conversationId} disabled={sending || loadingWorkspace || !conversations.length} onChange={(event) => chooseConversation(event.target.value)}>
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
                  <button key={conversation.id} className={conversation.id === conversationId ? "active" : ""} disabled={sending} aria-current={conversation.id === conversationId ? "page" : undefined} onClick={() => chooseConversation(conversation.id)}>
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
                <ScopePicker documents={documents} selected={searchScope} onChange={setScopeOverride} disabled={composerDisabled} />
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
                    <option value="basic">Basic search</option>
                    <option value="semantic" disabled={!researchStatus?.semantic_configured}>Semantic search</option>
                    <option value="agent" disabled={!researchStatus?.cloud_configured}>Agentic AI research</option>
                  </select>
                </label>
                {researchMode === "agent" && !activeReview && (
                  <label><input type="checkbox" checked={reviewFirst} disabled={sending}
                    onChange={(event) => setReviewFirst(event.target.checked)} />
                    Review before research
                  </label>
                )}
                {!activeReview && researchStatus?.cloud_configured &&
                  (researchMode === "agent" && !reviewFirst) && (
                  <label><input type="checkbox" checked={cloudConsent} disabled={sending}
                    onChange={(event) => setCloudConsent(event.target.checked)} />
                    Allow {providerName(primaryProvider)} to receive this question and selected excerpts for this request.
                  </label>
                )}
                {researchStatus && !researchStatus.cloud_configured && <small>Cloud research unavailable</small>}
                </div>
              </details>
              {activeReview && activeReview.status !== "awaiting_cloud_consent" && (
                <div className="researchControls researchReview" role="region" aria-label="Research review">
                  <p>{activeReview.state.input.question}</p>
                  {activeReview.status === "awaiting_clarification" ? (
                    <>
                      <p>{activeReview.state.clarification}</p>
                      <button type="button" className="secondaryButton" disabled={sending || (!question.trim() && scopeOverride === null)}
                        onClick={() => respondToReview("clarify")}>Save clarification</button>
                    </>
                  ) : (
                    <>
                      {researchStatus?.cloud_configured && (
                        <label><input type="checkbox" checked={cloudConsent} disabled={sending}
                          onChange={(event) => setCloudConsent(event.target.checked)} />
                          Allow {providerName(primaryProvider)} to receive this question and selected excerpts.
                        </label>
                      )}
                      <button type="button" className="primaryButton" disabled={sending}
                        onClick={() => respondToReview("approve")}>Approve research</button>
                    </>
                  )}
                  <button type="button" className="secondaryButton" disabled={sending}
                    onClick={() => respondToReview("cancel")}>Cancel research</button>
                </div>
              )}
              <div className="chatMessages" ref={messagesPaneRef}>
                {loadingMessages || loadingWorkspace ? (
                  <div className="chatEmpty" role="status"><span className="loadingSpinner" /><h2>{loadingWorkspace ? "Loading workspace" : "Restoring conversation"}</h2><p>Loading saved messages and sources…</p></div>
                ) : messages.length === 0 && !sending && !activeReview ? (
                  <div className="chatEmpty">
                    <span className="brandMark">D</span>
                    <h2>{conversationId ? "Ask your documents" : "Start a conversation"}</h2>
                    <p>{!conversationId ? "Create a conversation or open one from history." : !documents.length ? "Upload a document to ask questions about it." : "Choose a file above or ask across your workspace."}</p>
                    {conversationId && documents.length > 0 && (
                      <div className="promptSuggestions">
                        {(searchScope.length === 1 ? ["Summarize this document", "What are the main points?"] : ["List the documents in this workspace"]).map((prompt) => (
                          <button key={prompt} type="button" onClick={() => setQuestion(prompt)}>{prompt}</button>
                        ))}
                      </div>
                    )}
                    {!conversationId && <button className="primaryButton emptyAction" onClick={createConversation} disabled={busy || !workspaceId}>Create conversation</button>}
                    {conversationId && !documents.length && <button className="secondaryButton emptyAction" onClick={() => setTab("documents")}>Open documents</button>}
                  </div>
                ) : messages.map((message) => <ChatTurn key={message.id} message={message} documents={documents} />)}
                {activeReview?.status === "awaiting_cloud_consent" && !sending && (
                  <>
                    <article className="chatMessage user" aria-label="Your question">
                      <p>{activeReview.state.input.question}</p>
                    </article>
                    <article className="chatMessage assistant" aria-label="Cloud AI consent">
                      <div className="answerByline"><span aria-hidden="true" className="assistantMark">D</span>DocuMind</div>
                      <p>I can research this further with {providerName(consentPrimary)}.</p>
                      <div className="researchReview consentCard">
                        <strong>Allow cloud AI processing?</strong>
                        <p>{providerName(consentPrimary)} will receive your question and selected document excerpts. Your original files stay local.</p>
                        {offeredProviders.length > 1 && (
                          <label>
                            <input type="checkbox" checked={fallbackConsentId === activeReview.id}
                              onChange={(event) => setFallbackConsentId(event.target.checked ? activeReview.id : null)} />
                            {" "}Also allow {providerName(offeredProviders[1])} if {providerName(consentPrimary)} hits its quota.
                          </label>
                        )}
                        <button type="button" className="primaryButton" onClick={() => respondToReview("cloud")}>Allow for this request</button>
                        <button type="button" className="secondaryButton" onClick={() => respondToReview("local")}>Continue locally</button>
                      </div>
                    </article>
                  </>
                )}
                {sending && <>
                  <article className="chatMessage user" aria-label="Your question"><p>{pendingQuestion}</p></article>
                  <div className="thinkingIndicator" role="status"><span className="loadingSpinner small" />Searching your documents…</div>
                </>}
              </div>
              <form className="chatComposer" ref={composerFormRef} onSubmit={sendQuestion}>
                <textarea
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                      event.preventDefault();
                      composerFormRef.current?.requestSubmit();
                    }
                  }}
                  placeholder={activeReview?.status === "awaiting_clarification" ? "Clarify your research question or choose a source" : conversationId ? "Ask a question about your documents…" : "Create a conversation to begin…"}
                  aria-label="Ask your documents"
                  rows={2}
                  maxLength={4000}
                  disabled={composerDisabled || activeReview?.status === "waiting_approval" || activeReview?.status === "awaiting_cloud_consent"}
                />
                <button className="sendButton" disabled={composerDisabled || !!activeReview || !question.trim()} title="Send question" aria-label="Send question">{sending ? <span className="loadingSpinner small" /> : "↑"}</button>
              </form>
            </section>
          </div>
        )}
      </section>
    </main>
  );
}

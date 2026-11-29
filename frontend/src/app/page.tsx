"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/lib/auth";

export default function HomePage() {
  const router = useRouter();
  const { user, loading } = useAuth();

  useEffect(() => {
    if (!loading) router.replace(user ? "/app" : "/login");
  }, [loading, router, user]);

  return (
    <main className="bootScreen">
      <div className="brandMark">D</div>
      <p>Opening DocuMind…</p>
    </main>
  );
}

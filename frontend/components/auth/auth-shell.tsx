"use client";

import React from "react";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";

import { ParticleBackground } from "@/components/auth/particle-background";
import { SentinelLogo } from "@/components/auth/sentinel-logo";

interface AuthShellProps {
  children: React.ReactNode;
  mode: "login" | "register";
}

export function AuthShell({ children, mode }: AuthShellProps) {
  return (
    <div className="relative min-h-screen w-full overflow-x-hidden bg-[#050505] text-white selection:bg-[#8B5CF6]/30 selection:text-white">
      {/* Full-bleed 3D flowing white particle canvas */}
      <ParticleBackground />

      {/* Minimal top bar */}
      <header className="relative z-20 mx-auto flex h-20 w-full max-w-7xl items-center justify-between gap-3 px-4 sm:px-10">
        <Link
          href="/login"
          className="shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6] rounded-xl"
          aria-label="Sentinel AI home"
        >
          <SentinelLogo size="sm" />
        </Link>

        <nav aria-label="Authentication navigation" className="flex shrink-0 items-center gap-1.5 sm:gap-2 text-xs">
          <Link
            href="/login"
            className={`whitespace-nowrap rounded-full px-3 py-1.5 sm:px-3.5 font-medium transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6] ${
              mode === "login"
                ? "bg-white/[0.1] text-white ring-1 ring-white/15"
                : "text-[#A1A1AA] hover:text-white"
            }`}
          >
            Sign In
          </Link>
          <Link
            href="/register"
            className={`whitespace-nowrap rounded-full px-3 py-1.5 sm:px-3.5 font-medium transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6] ${
              mode === "register"
                ? "bg-[#8B5CF6] text-white shadow-[0_0_20px_rgba(139,92,246,0.35)]"
                : "text-[#A1A1AA] hover:text-white"
            }`}
          >
            <span className="sm:hidden">Sign Up</span>
            <span className="hidden sm:inline">Create Account</span>
          </Link>
        </nav>
      </header>

      {/* Main responsive stage */}
      <main className="relative z-10 mx-auto flex min-h-[calc(100vh-8rem)] w-full max-w-7xl items-center justify-center px-5 pb-12 pt-2 sm:px-10 lg:justify-between lg:gap-12">
        {/* Left editorial brand column (desktop) */}
        <section
          aria-label="Sentinel AI overview"
          className="hidden max-w-lg flex-col lg:flex auth-enter"
        >
          <div className="mb-6 inline-flex w-fit items-center gap-2 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 text-[11px] font-medium tracking-wide text-[#A1A1AA] backdrop-blur-md">
            <span className="h-1.5 w-1.5 rounded-full bg-[#8B5CF6] shadow-[0_0_8px_rgba(139,92,246,0.9)]" />
            AI-POWERED CODE REVIEW ASSISTANT
          </div>

          <h2 className="text-4xl font-semibold leading-[1.08] tracking-tight text-white xl:text-[3.25rem]">
            Intelligence Behind Every Line of Code.
          </h2>

          <p className="mt-5 max-w-md text-[15px] leading-relaxed text-[#A1A1AA]">
            Evidence-based static analysis, AI-assisted security reviews, and isolated
            verification built for engineering teams shipping critical software.
          </p>

          <div className="mt-10 flex items-center gap-6 border-t border-white/[0.08] pt-6 text-xs text-[#A1A1AA]">
            <div className="flex flex-col gap-1">
              <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-white/90">
                AST &amp; SAST
              </span>
              <span>Deterministic grounding</span>
            </div>
            <div className="h-7 w-px bg-white/[0.08]" />
            <div className="flex flex-col gap-1">
              <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-white/90">
                Multi-Tenant
              </span>
              <span>Isolated org RBAC</span>
            </div>
            <div className="h-7 w-px bg-white/[0.08]" />
            <div className="flex flex-col gap-1">
              <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-white/90">
                Verified
              </span>
              <span>Sandboxed patch checks</span>
            </div>
          </div>
        </section>

        {/* Right authentication card */}
        <section className="w-full max-w-[440px] auth-enter-delayed">
          {/* Mobile/Tablet brand tagline */}
          <div className="mb-6 text-center lg:hidden">
            <p className="text-[11px] font-medium uppercase tracking-[0.22em] text-[#A1A1AA]">
              Intelligence Behind Every Line of Code
            </p>
          </div>

          <div className="relative rounded-2xl border border-white/[0.09] bg-[#0a0a0d]/[0.72] p-7 shadow-[0_24px_80px_rgba(0,0,0,0.72),0_0_0_1px_rgba(255,255,255,0.03)_inset] backdrop-blur-2xl sm:p-8">
            {/* Subtle top hairline accent */}
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-10 top-0 h-px bg-gradient-to-r from-transparent via-[#8B5CF6]/70 to-transparent"
            />
            {children}
          </div>
        </section>
      </main>

      {/* Subtle footer */}
      <footer className="relative z-10 mx-auto flex h-12 w-full max-w-7xl items-center justify-center px-6 text-[11px] text-[#71717A] sm:justify-between sm:px-10">
        <span className="flex items-center gap-1.5">
          <ShieldCheck className="h-3.5 w-3.5 text-[#8B5CF6]/80" />
          Protected with salted scrypt hashing &amp; JWT sessions
        </span>
        <span className="hidden sm:inline font-mono text-[10px] tracking-wider text-[#52525B]">
          © {new Date().getFullYear()} SENTINEL AI
        </span>
      </footer>
    </div>
  );
}

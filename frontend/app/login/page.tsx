"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, KeyRound } from "lucide-react";

import {
  AuthAlert,
  AuthCheckbox,
  AuthInput,
  AuthSubmitButton,
  PasswordInput,
} from "@/components/auth/auth-fields";
import { AuthShell } from "@/components/auth/auth-shell";
import {
  ApiClientError,
  clearAuthSession,
  getStoredSession,
  sentinelApi,
} from "@/services/api";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function LoginPage() {
  const router = useRouter();
  const submitLockRef = useRef(false);

  const [checkingSession, setCheckingSession] = useState(true);
  const [view, setView] = useState<"login" | "forgot">("login");

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(true);

  const [fieldErrors, setFieldErrors] = useState<{ email?: string; password?: string }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  // Redirect already-authenticated users directly to the Sentinel AI dashboard
  useEffect(() => {
    let cancelled = false;
    const session = getStoredSession();
    if (!session.accessToken) {
      setCheckingSession(false);
      return;
    }

    sentinelApi
      .getMe()
      .then(() => {
        if (!cancelled) {
          router.replace("/");
        }
      })
      .catch(() => {
        clearAuthSession();
        if (!cancelled) {
          setCheckingSession(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [router]);

  const validateForm = (): boolean => {
    const errors: { email?: string; password?: string } = {};
    const trimmedEmail = email.trim();

    if (!trimmedEmail) {
      errors.email = "Email address is required.";
    } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
      errors.email = "Enter a valid email address.";
    }

    if (!password) {
      errors.password = "Password is required.";
    }

    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (submitLockRef.current || loading) return;

    setFormError(null);
    setSuccessMessage(null);
    if (!validateForm()) return;

    submitLockRef.current = true;
    setLoading(true);
    try {
      await sentinelApi.login(
        { email: email.trim(), password },
        { remember: rememberMe }
      );
      setSuccessMessage("Signed in successfully. Redirecting to your workspace…");
      router.replace("/");
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.status === 429) {
          setFormError("Too many sign-in attempts. Please wait a moment and try again.");
        } else {
          setFormError(err.message);
        }
      } else {
        setFormError(
          "Unable to reach the Sentinel AI API. Verify the backend server is running and NEXT_PUBLIC_API_URL is configured."
        );
      }
      submitLockRef.current = false;
      setLoading(false);
    }
  };

  return (
    <AuthShell mode="login">
      {checkingSession ? (
        <div className="flex flex-col items-center justify-center py-14 text-center">
          <div className="h-6 w-6 animate-spin rounded-full border-2 border-white/15 border-t-[#8B5CF6]" />
          <p className="mt-4 text-xs tracking-wide text-[#A1A1AA]">
            Verifying existing session…
          </p>
        </div>
      ) : view === "forgot" ? (
        <div className="space-y-6">
          <div className="space-y-2">
            <div className="mb-3 inline-flex h-10 w-10 items-center justify-center rounded-xl border border-[#8B5CF6]/30 bg-[#8B5CF6]/10 text-[#C4B5FD]">
              <KeyRound className="h-5 w-5" />
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">
              Password recovery
            </h1>
            <p className="text-sm text-[#A1A1AA]">
              Self-service password reset is not yet configured on this Sentinel AI backend.
            </p>
          </div>

          <AuthAlert variant="info">
            <p className="font-medium text-white">Backend configuration required</p>
            <p className="mt-1 text-[#D4D4D8]/90">
              This API currently exposes <code className="font-mono text-[11px] text-[#C4B5FD]">/auth/register</code>,{" "}
              <code className="font-mono text-[11px] text-[#C4B5FD]">/auth/login</code>,{" "}
              <code className="font-mono text-[11px] text-[#C4B5FD]">/auth/refresh</code>,{" "}
              <code className="font-mono text-[11px] text-[#C4B5FD]">/auth/logout</code>, and{" "}
              <code className="font-mono text-[11px] text-[#C4B5FD]">/auth/me</code> — no password reset
              email endpoint is configured.
            </p>
            <p className="mt-2 text-[#D4D4D8]/80">
              Contact your organization Owner or server administrator to update your credentials.
            </p>
          </AuthAlert>

          <button
            type="button"
            onClick={() => {
              setView("login");
              setFormError(null);
            }}
            className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl border border-white/[0.12] bg-white/[0.04] text-sm font-medium text-white transition-all hover:border-white/[0.22] hover:bg-white/[0.07] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6]"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Sign In
          </button>
        </div>
      ) : (
        <div className="space-y-6">
          <div className="space-y-2">
            <h1 className="text-[1.75rem] font-semibold tracking-tight text-white">
              Welcome Back.
            </h1>
            <p className="text-sm text-[#A1A1AA]">
              Your code deserves intelligent protection.
            </p>
          </div>

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {formError ? <AuthAlert variant="error">{formError}</AuthAlert> : null}
            {successMessage ? <AuthAlert variant="success">{successMessage}</AuthAlert> : null}

            <AuthInput
              id="login-email"
              name="email"
              type="email"
              label="Email address"
              autoComplete="email"
              autoFocus
              required
              placeholder="developer@company.com"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                if (fieldErrors.email) setFieldErrors((p) => ({ ...p, email: undefined }));
              }}
              error={fieldErrors.email}
              disabled={loading}
            />

            <PasswordInput
              id="login-password"
              name="password"
              label="Password"
              autoComplete="current-password"
              required
              placeholder="Enter your password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                if (fieldErrors.password) setFieldErrors((p) => ({ ...p, password: undefined }));
              }}
              error={fieldErrors.password}
              disabled={loading}
              labelRight={
                <button
                  type="button"
                  onClick={() => {
                    setFormError(null);
                    setSuccessMessage(null);
                    setView("forgot");
                  }}
                  className="text-[11px] font-medium text-[#A1A1AA] transition-colors hover:text-[#C4B5FD] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6] rounded"
                >
                  Forgot password?
                </button>
              }
            />

            <div className="pt-0.5">
              <AuthCheckbox
                id="remember-me"
                checked={rememberMe}
                onChange={setRememberMe}
              >
                Remember me on this device
              </AuthCheckbox>
            </div>

            <div className="pt-1">
              <AuthSubmitButton loading={loading} loadingLabel="Signing in…">
                <span>Sign In</span>
                <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5" />
              </AuthSubmitButton>
            </div>
          </form>

          <div className="border-t border-white/[0.07] pt-5 text-center text-xs text-[#A1A1AA]">
            Don&apos;t have an account?{" "}
            <Link
              href="/register"
              className="font-medium text-[#C4B5FD] transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6] rounded"
            >
              Create an account
            </Link>
          </div>
        </div>
      )}
    </AuthShell>
  );
}

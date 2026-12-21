"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, ChevronDown, ChevronUp } from "lucide-react";

import {
  AuthAlert,
  AuthCheckbox,
  AuthInput,
  AuthSubmitButton,
  PasswordInput,
  PasswordStrengthMeter,
} from "@/components/auth/auth-fields";
import { AuthShell } from "@/components/auth/auth-shell";
import {
  ApiClientError,
  clearAuthSession,
  getStoredSession,
  sentinelApi,
} from "@/services/api";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface SignupFieldErrors {
  fullName?: string;
  email?: string;
  organizationName?: string;
  password?: string;
  confirmPassword?: string;
  terms?: string;
}

export default function RegisterPage() {
  const router = useRouter();
  const submitLockRef = useRef(false);

  const [checkingSession, setCheckingSession] = useState(true);
  const [showOrgField, setShowOrgField] = useState(false);
  const [showTermsNote, setShowTermsNote] = useState(false);

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [acceptedTerms, setAcceptedTerms] = useState(false);

  const [fieldErrors, setFieldErrors] = useState<SignupFieldErrors>({});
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
    const errors: SignupFieldErrors = {};
    const trimmedName = fullName.trim();
    const trimmedEmail = email.trim();
    const trimmedOrg = organizationName.trim();

    if (trimmedName.length < 2) {
      errors.fullName = "Full name must be at least 2 characters.";
    } else if (trimmedName.length > 200) {
      errors.fullName = "Full name must be 200 characters or fewer.";
    }

    if (!trimmedEmail) {
      errors.email = "Email address is required.";
    } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
      errors.email = "Enter a valid email address.";
    }

    if (trimmedOrg && trimmedOrg.length < 2) {
      errors.organizationName = "Organization name must be at least 2 characters.";
    }

    if (password.length < 8) {
      errors.password = "Password must be at least 8 characters.";
    } else if (password.length > 128) {
      errors.password = "Password must be 128 characters or fewer.";
    }

    if (!confirmPassword) {
      errors.confirmPassword = "Please confirm your password.";
    } else if (confirmPassword !== password) {
      errors.confirmPassword = "Passwords do not match.";
    }

    if (!acceptedTerms) {
      errors.terms = "You must accept the Terms and Conditions to continue.";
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
      await sentinelApi.register({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        organization_name: organizationName.trim() || undefined,
      });
      setSuccessMessage("Account created. Launching your Sentinel AI workspace…");
      router.replace("/");
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.status === 429) {
          setFormError("Too many registration attempts. Please wait a moment and try again.");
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
    <AuthShell mode="register">
      {checkingSession ? (
        <div className="flex flex-col items-center justify-center py-14 text-center">
          <div className="h-6 w-6 animate-spin rounded-full border-2 border-white/15 border-t-[#8B5CF6]" />
          <p className="mt-4 text-xs tracking-wide text-[#A1A1AA]">
            Verifying existing session…
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          <div className="space-y-1.5">
            <h1 className="text-[1.75rem] font-semibold tracking-tight text-white">
              Join Sentinel AI.
            </h1>
            <p className="text-sm text-[#A1A1AA]">
              Start building better, safer code with AI.
            </p>
          </div>

          <form onSubmit={handleSubmit} noValidate className="space-y-3.5">
            {formError ? <AuthAlert variant="error">{formError}</AuthAlert> : null}
            {successMessage ? <AuthAlert variant="success">{successMessage}</AuthAlert> : null}

            <AuthInput
              id="register-full-name"
              name="full_name"
              type="text"
              label="Full name"
              autoComplete="name"
              autoFocus
              required
              minLength={2}
              maxLength={200}
              placeholder="Ada Lovelace"
              value={fullName}
              onChange={(e) => {
                setFullName(e.target.value);
                if (fieldErrors.fullName) setFieldErrors((p) => ({ ...p, fullName: undefined }));
              }}
              error={fieldErrors.fullName}
              disabled={loading}
            />

            <AuthInput
              id="register-email"
              name="email"
              type="email"
              label="Email address"
              autoComplete="email"
              required
              placeholder="ada@company.com"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                if (fieldErrors.email) setFieldErrors((p) => ({ ...p, email: undefined }));
              }}
              error={fieldErrors.email}
              disabled={loading}
            />

            <div className="space-y-2">
              <PasswordInput
                id="register-password"
                name="password"
                label="Password"
                autoComplete="new-password"
                required
                minLength={8}
                maxLength={128}
                placeholder="At least 8 characters"
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (fieldErrors.password) setFieldErrors((p) => ({ ...p, password: undefined }));
                  if (fieldErrors.confirmPassword && confirmPassword === e.target.value) {
                    setFieldErrors((p) => ({ ...p, confirmPassword: undefined }));
                  }
                }}
                error={fieldErrors.password}
                disabled={loading}
              />
              <PasswordStrengthMeter password={password} />
            </div>

            <PasswordInput
              id="register-confirm-password"
              name="confirm_password"
              label="Confirm password"
              autoComplete="new-password"
              required
              placeholder="Re-enter your password"
              value={confirmPassword}
              onChange={(e) => {
                setConfirmPassword(e.target.value);
                if (fieldErrors.confirmPassword) {
                  setFieldErrors((p) => ({ ...p, confirmPassword: undefined }));
                }
              }}
              error={fieldErrors.confirmPassword}
              disabled={loading}
            />

            {/* Optional organization name supported by existing backend schema */}
            <div className="pt-0.5">
              <button
                type="button"
                onClick={() => setShowOrgField((prev) => !prev)}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-[#A1A1AA] transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6] rounded"
              >
                {showOrgField ? (
                  <ChevronUp className="h-3.5 w-3.5" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" />
                )}
                {showOrgField ? "Hide organization name" : "Add organization name (optional)"}
              </button>

              {showOrgField ? (
                <div className="mt-2.5">
                  <AuthInput
                    id="register-org-name"
                    name="organization_name"
                    type="text"
                    label="Organization name"
                    hint="Defaults to your personal workspace"
                    maxLength={200}
                    placeholder="Acme Engineering"
                    value={organizationName}
                    onChange={(e) => {
                      setOrganizationName(e.target.value);
                      if (fieldErrors.organizationName) {
                        setFieldErrors((p) => ({ ...p, organizationName: undefined }));
                      }
                    }}
                    error={fieldErrors.organizationName}
                    disabled={loading}
                  />
                </div>
              ) : null}
            </div>

            <div className="pt-1">
              <AuthCheckbox
                id="accept-terms"
                checked={acceptedTerms}
                onChange={(checked) => {
                  setAcceptedTerms(checked);
                  if (fieldErrors.terms && checked) {
                    setFieldErrors((p) => ({ ...p, terms: undefined }));
                  }
                }}
                error={fieldErrors.terms}
              >
                I agree to the{" "}
                <button
                  type="button"
                  onClick={(e) => {
                    e.preventDefault();
                    setShowTermsNote((prev) => !prev);
                  }}
                  className="font-medium text-[#C4B5FD] underline decoration-[#8B5CF6]/40 underline-offset-2 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6] rounded"
                >
                  Terms and Conditions
                </button>
              </AuthCheckbox>

              {showTermsNote ? (
                <div className="mt-2.5 rounded-xl border border-white/[0.08] bg-white/[0.03] p-3 text-[11px] leading-relaxed text-[#A1A1AA]">
                  By creating an account, you initialize an isolated tenant organization with Owner
                  RBAC. Your credentials are protected using salted scrypt hashing. Only upload or
                  connect code repositories you are authorized to review.
                </div>
              ) : null}
            </div>

            <div className="pt-1">
              <AuthSubmitButton loading={loading} loadingLabel="Creating account…">
                <span>Create Account</span>
                <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5" />
              </AuthSubmitButton>
            </div>
          </form>

          <div className="border-t border-white/[0.07] pt-4 text-center text-xs text-[#A1A1AA]">
            Already have an account?{" "}
            <Link
              href="/login"
              className="font-medium text-[#C4B5FD] transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6] rounded"
            >
              Sign in
            </Link>
          </div>
        </div>
      )}
    </AuthShell>
  );
}

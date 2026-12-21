"use client";

import React, { useState } from "react";
import { AlertCircle, Check, CheckCircle2, Eye, EyeOff, Loader2 } from "lucide-react";

import { cn } from "@/lib/utils";

interface AuthInputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label: string;
  id: string;
  error?: string | null;
  hint?: string;
}

export const AuthInput = React.forwardRef<HTMLInputElement, AuthInputProps>(
  ({ label, id, error, hint, className, ...props }, ref) => (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={id} className="text-[12px] font-medium tracking-wide text-[#D4D4D8]">
          {label}
        </label>
        {hint ? <span className="text-[11px] text-[#71717A]">{hint}</span> : null}
      </div>
      <input
        ref={ref}
        id={id}
        aria-invalid={error ? "true" : "false"}
        aria-describedby={error ? `${id}-error` : undefined}
        className={cn(
          "auth-input flex h-11 w-full rounded-xl border bg-white/[0.03] px-3.5 text-sm text-white placeholder:text-[#52525B] transition-all duration-200",
          "border-white/[0.1] hover:border-white/[0.18]",
          "focus:border-[#8B5CF6] focus:bg-white/[0.05] focus:outline-none focus:ring-2 focus:ring-[#8B5CF6]/25",
          "disabled:cursor-not-allowed disabled:opacity-50",
          error && "border-rose-500/60 focus:border-rose-500 focus:ring-rose-500/20",
          className
        )}
        {...props}
      />
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-[11px] text-rose-400">
          {error}
        </p>
      ) : null}
    </div>
  )
);
AuthInput.displayName = "AuthInput";

interface PasswordInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: string;
  id: string;
  error?: string | null;
  labelRight?: React.ReactNode;
}

export const PasswordInput = React.forwardRef<HTMLInputElement, PasswordInputProps>(
  ({ label, id, error, labelRight, className, ...props }, ref) => {
    const [visible, setVisible] = useState(false);

    return (
      <div className="space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <label htmlFor={id} className="text-[12px] font-medium tracking-wide text-[#D4D4D8]">
            {label}
          </label>
          {labelRight}
        </div>
        <div className="relative">
          <input
            ref={ref}
            id={id}
            type={visible ? "text" : "password"}
            aria-invalid={error ? "true" : "false"}
            aria-describedby={error ? `${id}-error` : undefined}
            className={cn(
              "auth-input flex h-11 w-full rounded-xl border bg-white/[0.03] pl-3.5 pr-11 text-sm text-white placeholder:text-[#52525B] transition-all duration-200",
              "border-white/[0.1] hover:border-white/[0.18]",
              "focus:border-[#8B5CF6] focus:bg-white/[0.05] focus:outline-none focus:ring-2 focus:ring-[#8B5CF6]/25",
              "disabled:cursor-not-allowed disabled:opacity-50",
              error && "border-rose-500/60 focus:border-rose-500 focus:ring-rose-500/20",
              className
            )}
            {...props}
          />
          <button
            type="button"
            onClick={() => setVisible((prev) => !prev)}
            aria-label={visible ? "Hide password" : "Show password"}
            aria-pressed={visible}
            className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-[#71717A] transition-colors hover:bg-white/[0.06] hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6]"
          >
            {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
          </button>
        </div>
        {error ? (
          <p id={`${id}-error`} role="alert" className="text-[11px] text-rose-400">
            {error}
          </p>
        ) : null}
      </div>
    );
  }
);
PasswordInput.displayName = "PasswordInput";

export function evaluatePasswordStrength(password: string): {
  score: number;
  label: string;
  barColor: string;
  textColor: string;
  checks: {
    minLength: boolean;
    hasMixedCase: boolean;
    hasNumber: boolean;
    hasSpecial: boolean;
  };
} {
  const checks = {
    minLength: password.length >= 8,
    hasMixedCase: /[a-z]/.test(password) && /[A-Z]/.test(password),
    hasNumber: /\d/.test(password),
    hasSpecial: /[^A-Za-z0-9]/.test(password),
  };

  if (!password) {
    return { score: 0, label: "", barColor: "bg-white/10", textColor: "text-[#71717A]", checks };
  }

  let score = 0;
  if (checks.minLength) score += 1;
  if (checks.hasMixedCase) score += 1;
  if (checks.hasNumber) score += 1;
  if (checks.hasSpecial) score += 1;
  if (password.length >= 12 && score >= 3) score = 4;

  const map: Record<number, { label: string; barColor: string; textColor: string }> = {
    0: { label: "Too short", barColor: "bg-rose-500", textColor: "text-rose-400" },
    1: { label: "Weak", barColor: "bg-rose-500", textColor: "text-rose-400" },
    2: { label: "Fair", barColor: "bg-amber-400", textColor: "text-amber-300" },
    3: { label: "Strong", barColor: "bg-[#8B5CF6]", textColor: "text-[#C4B5FD]" },
    4: { label: "Excellent", barColor: "bg-emerald-400", textColor: "text-emerald-300" },
  };

  return { score, ...map[score], checks };
}

export function PasswordStrengthMeter({ password }: { password: string }) {
  if (!password) return null;
  const result = evaluatePasswordStrength(password);

  return (
    <div className="space-y-2 pt-0.5" aria-live="polite">
      <div className="flex items-center justify-between gap-3">
        <div className="grid flex-1 grid-cols-4 gap-1.5">
          {[1, 2, 3, 4].map((segment) => (
            <div
              key={segment}
              className={cn(
                "h-1 rounded-full transition-all duration-300",
                result.score >= segment ? result.barColor : "bg-white/[0.08]"
              )}
            />
          ))}
        </div>
        <span className={cn("text-[11px] font-medium min-w-[58px] text-right", result.textColor)}>
          {result.label}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] text-[#71717A]">
        <StrengthCheck met={result.checks.minLength} label="8+ characters" />
        <StrengthCheck met={result.checks.hasMixedCase} label="Upper & lowercase" />
        <StrengthCheck met={result.checks.hasNumber} label="Includes a number" />
        <StrengthCheck met={result.checks.hasSpecial} label="Special symbol" />
      </div>
    </div>
  );
}

function StrengthCheck({ met, label }: { met: boolean; label: string }) {
  return (
    <span className={cn("flex items-center gap-1.5 transition-colors", met && "text-[#D4D4D8]")}>
      <span
        className={cn(
          "flex h-3 w-3 items-center justify-center rounded-full border transition-colors",
          met
            ? "border-[#8B5CF6]/70 bg-[#8B5CF6]/20 text-[#C4B5FD]"
            : "border-white/15 bg-transparent text-transparent"
        )}
      >
        <Check className="h-2 w-2" strokeWidth={3} />
      </span>
      {label}
    </span>
  );
}

interface AuthCheckboxProps {
  id: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  children: React.ReactNode;
  error?: string | null;
}

export function AuthCheckbox({ id, checked, onChange, children, error }: AuthCheckboxProps) {
  return (
    <div className="space-y-1">
      <label
        htmlFor={id}
        className="group inline-flex cursor-pointer items-start gap-2.5 select-none text-[12px] leading-snug text-[#A1A1AA] hover:text-[#D4D4D8] transition-colors"
      >
        <span className="relative mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center">
          <input
            id={id}
            type="checkbox"
            checked={checked}
            onChange={(e) => onChange(e.target.checked)}
            className="peer sr-only"
          />
          <span
            className={cn(
              "flex h-4 w-4 items-center justify-center rounded-[5px] border transition-all duration-150",
              "border-white/20 bg-white/[0.03] group-hover:border-white/35",
              "peer-checked:border-[#8B5CF6] peer-checked:bg-[#8B5CF6] peer-checked:shadow-[0_0_12px_rgba(139,92,246,0.45)]",
              "peer-focus-visible:ring-2 peer-focus-visible:ring-[#8B5CF6] peer-focus-visible:ring-offset-2 peer-focus-visible:ring-offset-[#0a0a0d]",
              error && !checked && "border-rose-500/60"
            )}
          >
            <Check
              className={cn("h-3 w-3 text-white transition-transform duration-150", checked ? "scale-100" : "scale-0")}
              strokeWidth={3}
            />
          </span>
        </span>
        <span>{children}</span>
      </label>
      {error ? (
        <p role="alert" className="text-[11px] text-rose-400 pl-6">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export function AuthAlert({
  variant,
  children,
}: {
  variant: "error" | "success" | "info";
  children: React.ReactNode;
}) {
  const styles =
    variant === "error"
      ? "border-rose-500/30 bg-rose-500/[0.08] text-rose-300"
      : variant === "success"
      ? "border-emerald-500/30 bg-emerald-500/[0.08] text-emerald-300"
      : "border-[#8B5CF6]/35 bg-[#8B5CF6]/[0.08] text-[#DDD6FE]";

  const Icon = variant === "success" ? CheckCircle2 : AlertCircle;

  return (
    <div
      role={variant === "error" ? "alert" : "status"}
      className={cn("flex items-start gap-2.5 rounded-xl border p-3 text-xs leading-relaxed", styles)}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

interface AuthSubmitButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  loading?: boolean;
  loadingLabel: string;
  children: React.ReactNode;
}

export function AuthSubmitButton({
  loading = false,
  loadingLabel,
  children,
  className,
  disabled,
  ...props
}: AuthSubmitButtonProps) {
  return (
    <button
      type="submit"
      disabled={disabled || loading}
      className={cn(
        "group relative inline-flex h-11 w-full items-center justify-center gap-2 overflow-hidden rounded-xl text-sm font-medium text-white transition-all duration-200",
        "bg-gradient-to-r from-[#8B5CF6] via-[#7C3AED] to-[#6D28D9]",
        "shadow-[0_0_24px_rgba(139,92,246,0.28),0_1px_0_rgba(255,255,255,0.22)_inset]",
        "hover:brightness-110 hover:shadow-[0_0_32px_rgba(139,92,246,0.45),0_1px_0_rgba(255,255,255,0.28)_inset]",
        "active:scale-[0.99]",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B5CF6] focus-visible:ring-offset-2 focus-visible:ring-offset-[#0a0a0d]",
        "disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:brightness-100 disabled:active:scale-100",
        className
      )}
      {...props}
    >
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 -translate-x-full bg-gradient-to-r from-transparent via-white/15 to-transparent transition-transform duration-700 group-hover:translate-x-full"
      />
      {loading ? (
        <>
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>{loadingLabel}</span>
        </>
      ) : (
        <span className="relative flex items-center gap-2">{children}</span>
      )}
    </button>
  );
}

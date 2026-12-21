import React from "react";

interface SentinelLogoProps {
  size?: "sm" | "md" | "lg";
  showSubtitle?: boolean;
  className?: string;
}

export function SentinelLogo({
  size = "md",
  showSubtitle = false,
  className = "",
}: SentinelLogoProps) {
  const iconDim = size === "lg" ? "h-10 w-10" : size === "sm" ? "h-7 w-7" : "h-8 w-8";
  const textClass =
    size === "lg"
      ? "text-xl tracking-[0.22em]"
      : size === "sm"
      ? "text-sm tracking-[0.18em]"
      : "text-base tracking-[0.2em]";

  return (
    <div className={`inline-flex items-center gap-2.5 sm:gap-3 select-none whitespace-nowrap shrink-0 ${className}`}>
      <div
        className={`relative flex shrink-0 items-center justify-center rounded-xl border border-white/15 bg-white/[0.04] shadow-[0_0_24px_rgba(139,92,246,0.22)] ${iconDim}`}
      >
        <svg
          viewBox="0 0 32 32"
          fill="none"
          aria-hidden="true"
          className="h-[62%] w-[62%]"
        >
          <defs>
            <linearGradient id="sentinel-mark-grad" x1="4" y1="3" x2="28" y2="29" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#FFFFFF" />
              <stop offset="65%" stopColor="#E4E4E7" />
              <stop offset="100%" stopColor="#8B5CF6" />
            </linearGradient>
          </defs>
          <path
            d="M16 3L27 7.5V15.4C27 22.1 22.3 27.6 16 29.2C9.7 27.6 5 22.1 5 15.4V7.5L16 3Z"
            stroke="url(#sentinel-mark-grad)"
            strokeWidth="1.9"
            strokeLinejoin="round"
          />
          <path
            d="M11.5 16.2L14.6 19.3L20.8 12.6"
            stroke="#8B5CF6"
            strokeWidth="2.1"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 rounded-xl ring-1 ring-inset ring-white/10"
        />
      </div>
      <div className="flex flex-col leading-none">
        <span className={`font-semibold uppercase text-white ${textClass}`}>
          Sentinel <span className="text-[#8B5CF6]">AI</span>
        </span>
        {showSubtitle ? (
          <span className="mt-1 text-[10px] uppercase tracking-[0.24em] text-[#A1A1AA]">
            Code Review Intelligence
          </span>
        ) : null}
      </div>
    </div>
  );
}

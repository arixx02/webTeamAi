// Project settings: providers, models, fallback policy, allowlist, grants.
"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Json, ModelCatalog, ProviderInfo } from "@/lib/types";
import { AGENT_KEYS } from "@/lib/agents";
import { Btn, cx } from "./ui";

const MODEL_HINTS = [
  "openrouter/auto",
  "openai/gpt-4o-mini",
  "openai/gpt-4o",
  "anthropic/claude-sonnet-4.5",
  "anthropic/claude-haiku-4.5",
  "gemini/gemini-2.5-flash",
  "ollama/llama3.1",
];

const FALLBACK_MODES = [
  { key: "auto", label: "Auto", desc: "Switch silently, notify you after." },
  { key: "ask", label: "Ask", desc: "Pause and let me pick the model." },
  { key: "fail", label: "Fail", desc: "Stop the run on any model error." },
];

function Section({
  title,
  hint,
  children,
  saved,
  onSave,
}: {
  title: string;
  hint?: string;
  children: React.ReactNode;
  saved: boolean;
  onSave: () => void;
}) {
  return (
    <div className="border-b border-slate-800/70 p-4">
      <div className="mb-2.5 flex items-center justify-between">
        <div>
          <div className="text-xs font-bold uppercase tracking-wider text-slate-400">{title}</div>
          {hint && <div className="mt-0.5 text-[11px] text-slate-600">{hint}</div>}
        </div>
        <div className="flex items-center gap-2">
          {saved && <span className="text-[11px] text-emerald-500">saved ✓</span>}
          <Btn variant="ghost" className="!px-2.5 !py-1 !text-xs" onClick={onSave}>
            Save
          </Btn>
        </div>
      </div>
      {children}
    </div>
  );
}

const inputCls =
  "w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-200 placeholder:text-slate-600 focus:border-indigo-500 focus:outline-none";

function ModelSelect({
  value,
  onChange,
  grouped,
  placeholder = "— default —",
  disabled = false,
}: {
  value: string;
  onChange: (v: string) => void;
  grouped: Record<string, string[]>;
  placeholder?: string;
  disabled?: boolean;
}) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const filtered: Record<string, string[]> = {};
  for (const [provider, models] of Object.entries(grouped)) {
    const kept = q
      ? models.filter(
          (m) => m.toLowerCase().includes(q) || provider.toLowerCase().includes(q),
        )
      : models;
    if (kept.length) filtered[provider] = kept;
  }
  const visible = Object.values(filtered).flat();
  const custom = value && !Object.values(grouped).flat().includes(value);
  return (
    <div>
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search models…"
        disabled={disabled}
        className={cx(inputCls, "!py-1 !text-[11px]")}
      />
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        className={cx(inputCls, "mt-1 !text-xs")}
      >
        <option value="">{placeholder}</option>
        {value && !visible.includes(value) && (
          <option value={value}>{value}{custom ? " (custom)" : " (current)"}</option>
        )}
        {Object.entries(filtered).map(([provider, models]) => (
          <optgroup key={provider} label={provider}>
            {models.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </optgroup>
        ))}
        {q && visible.length === 0 && <option disabled>No matches</option>}
      </select>
    </div>
  );
}

export function SettingsPanel({ projectId }: { projectId: string }) {
  const [settings, setSettings] = useState<Record<string, Json>>({});
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [catalog, setCatalog] = useState<ModelCatalog | null>(null);
  const [savedKey, setSavedKey] = useState<string | null>(null);
  const [chainInput, setChainInput] = useState("");
  const [chainInputs, setChainInputs] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, p, m] = await Promise.all([
        api.get<Record<string, Json>>("/api/settings"),
        api.get<ProviderInfo[]>("/api/providers"),
        api.get<ModelCatalog>("/api/models"),
      ]);
      setSettings(s);
      setProviders(p);
      setCatalog(m);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (cancelled) return;
      await load();
    })();
    return () => {
      cancelled = true;
    };
  }, [load]);

  const patch = (key: string, value: unknown) =>
    setSettings((s) => ({ ...s, [key]: value }));

  const save = async (key: string) => {
    try {
      await api.put("/api/settings", { key, value: settings[key] ?? null });
      setSavedKey(key);
      setTimeout(() => setSavedKey((k) => (k === key ? null : k)), 1800);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const saveMany = async (keys: string[]) => {
    try {
      for (const key of keys) {
        await api.put("/api/settings", { key, value: settings[key] ?? null });
      }
      setSavedKey("team-models");
      setTimeout(() => setSavedKey((k) => (k === "team-models" ? null : k)), 1800);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const agentModels = settings.agent_models ?? {};
  const chain: string[] = settings.fallback_chain ?? [];
  const allowlist: { type: string; pattern: string }[] = settings.allowlist ?? [];
  const grants: string[] = settings[`grants:${projectId}`] ?? [];
  const modelOptions = Array.from(
    new Set([
      ...(settings.default_model ? [String(settings.default_model)] : []),
      ...(catalog?.models.map((m) => m.model) ?? []),
      ...MODEL_HINTS,
    ]),
  );
  const liveProviders = Array.from(
    new Set(catalog?.models.map((m) => m.provider) ?? []),
  ).filter((p) => p !== "Suggested");
  const groupedModels = (catalog?.models ?? []).reduce<Record<string, string[]>>(
    (acc, m) => {
      (acc[m.provider] ??= []).push(m.model);
      return acc;
    },
    {},
  );
  const agentChains: Record<string, string[]> = settings.agent_fallback_chains ?? {};
  const agentModes: Record<string, string> = settings.agent_fallback_modes ?? {};
  const parts = [
    { key: "supervisor", label: "Supervisor" },
    ...AGENT_KEYS.map((r) => ({ key: r, label: r.replace("_", " ") })),
  ];
  const partModel = (key: string) =>
    key === "supervisor"
      ? String(settings.supervisor_model ?? "")
      : String(agentModels[key] ?? "");
  const setPartModel = (key: string, value: string) =>
    key === "supervisor"
      ? patch("supervisor_model", value)
      : patch("agent_models", { ...agentModels, [key]: value });

  return (
    <div className="h-full overflow-y-auto pb-8">
      {error && (
        <div className="m-3 rounded-lg border border-rose-800/60 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}

      {/* providers */}
      <div className="border-b border-slate-800/70 p-4">
        <div className="mb-2 text-xs font-bold uppercase tracking-wider text-slate-400">
          Provider keys
        </div>
        <div className="grid grid-cols-2 gap-1.5">
          {providers.map((p) => (
            <div
              key={p.env}
              className={cx(
                "flex items-center gap-1.5 rounded-md border px-2 py-1.5 text-[11px]",
                p.configured
                  ? "border-emerald-900/70 bg-emerald-950/30 text-emerald-300"
                  : "border-slate-800 bg-slate-950/40 text-slate-600",
              )}
              title={p.env}
            >
              <span
                className="h-1.5 w-1.5 rounded-full"
                style={{ background: p.configured ? "#34d399" : "#475569" }}
              />
              <span className="truncate">{p.provider}</span>
            </div>
          ))}
        </div>
        <p className="mt-2 text-[10.5px] leading-snug text-slate-600">
          Keys are read from <code className="font-mono">backend/.env</code> at startup. Set them
          there and restart the backend.
        </p>
      </div>

      {/* models */}
      <Section
        title="Models"
        hint="LiteLLM model names — anything the gateway supports"
        saved={savedKey === "default_model"}
        onSave={() => save("default_model")}
      >
        <label className="mb-1.5 block text-[11px] text-slate-500">
          Available models{catalog ? ` (${catalog.models.length})` : " (loading…)"}
        </label>
        <select
          value={settings.default_model ?? ""}
          onChange={(e) => patch("default_model", e.target.value)}
          disabled={!catalog}
          className={inputCls}
        >
          <option value="">— choose a model —</option>
          {settings.default_model && !modelOptions.includes(String(settings.default_model)) && (
            <option value={String(settings.default_model)}>
              {String(settings.default_model)} (custom)
            </option>
          )}
          {Object.entries(groupedModels).map(([provider, models]) => (
            <optgroup key={provider} label={provider}>
              {models.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
        <p className="mt-1 text-[10px] text-slate-600">
          Pick from your keys above, then click Save — or type any LiteLLM id below.
        </p>

        <label className="mb-1.5 mt-3 block text-[11px] text-slate-500">
          Default model (custom / typed)
        </label>
        <input
          list="model-hints"
          value={settings.default_model ?? ""}
          onChange={(e) => patch("default_model", e.target.value)}
          placeholder="openai/gpt-4o-mini"
          className={inputCls}
        />
        <datalist id="model-hints">
          {modelOptions.map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>
        <p className="mt-1.5 text-[10.5px] leading-snug text-slate-600">
          {catalog && liveProviders.length > 0
            ? `${catalog.models.length} models loaded from ${liveProviders.join(", ")} — grouped in the picker above.`
            : "Live catalog unavailable — typical LiteLLM names listed; any valid model id works."}
        </p>
        {catalog?.warnings.map((w) => (
          <p key={w} className="text-[10px] leading-snug text-amber-600/80">{w}</p>
        ))}

      </Section>

      {/* per-role models + fallbacks */}
      <Section
        title="Team models & fallbacks"
        hint="Per member: model, fallback chain, mode. Blank = global defaults."
        saved={savedKey === "team-models"}
        onSave={() =>
          saveMany([
            "agent_models",
            "supervisor_model",
            "agent_fallback_chains",
            "agent_fallback_modes",
          ])
        }
      >
        <div className="space-y-2">
          {parts.map((part) => (
            <div
              key={part.key}
              className="rounded-lg border border-slate-800 bg-slate-950/40 p-2.5"
            >
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-[11px] font-semibold capitalize text-slate-300">
                  {part.label}
                </span>
                <span className="truncate pl-2 text-[10px] text-slate-600">
                  {partModel(part.key) || "global default"}
                </span>
              </div>
              <ModelSelect
                value={partModel(part.key)}
                onChange={(v) => setPartModel(part.key, v)}
                grouped={groupedModels}
                disabled={!catalog}
              />
              <div className="mt-1.5 flex gap-1.5">
                <input
                  list="model-hints"
                  value={chainInputs[part.key] ?? ""}
                  onChange={(e) =>
                    setChainInputs((s) => ({ ...s, [part.key]: e.target.value }))
                  }
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && (chainInputs[part.key] ?? "").trim()) {
                      patch("agent_fallback_chains", {
                        ...agentChains,
                        [part.key]: [
                          ...(agentChains[part.key] ?? []),
                          chainInputs[part.key].trim(),
                        ],
                      });
                      setChainInputs((s) => ({ ...s, [part.key]: "" }));
                    }
                  }}
                  placeholder="fallback model id…"
                  className={cx(inputCls, "!text-[11px]")}
                />
                <Btn
                  variant="ghost"
                  className="!text-xs"
                  disabled={!(chainInputs[part.key] ?? "").trim()}
                  onClick={() => {
                    patch("agent_fallback_chains", {
                      ...agentChains,
                      [part.key]: [
                        ...(agentChains[part.key] ?? []),
                        (chainInputs[part.key] ?? "").trim(),
                      ],
                    });
                    setChainInputs((s) => ({ ...s, [part.key]: "" }));
                  }}
                >
                  +
                </Btn>
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-1">
                {(agentChains[part.key] ?? []).length === 0 && (
                  <span className="text-[10px] text-slate-600">
                    {chain.length ? `global: ${chain.join(" → ")}` : "no fallbacks"}
                  </span>
                )}
                {(agentChains[part.key] ?? []).map((m, i) => (
                  <span
                    key={`${m}-${i}`}
                    className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-slate-300"
                  >
                    {i + 1}. {m}
                    <button
                      className="text-slate-600 hover:text-rose-400"
                      onClick={() =>
                        patch("agent_fallback_chains", {
                          ...agentChains,
                          [part.key]: (agentChains[part.key] ?? []).filter(
                            (_, j) => j !== i,
                          ),
                        })
                      }
                    >
                      ✕
                    </button>
                  </span>
                ))}
              </div>
              <div className="mt-1.5 flex gap-1">
                {FALLBACK_MODES.map((m) => {
                  const active = (agentModes[part.key] ?? "global") === m.key;
                  return (
                    <button
                      key={m.key}
                      title={m.desc}
                      onClick={() =>
                        patch("agent_fallback_modes", {
                          ...agentModes,
                          [part.key]: m.key,
                        })
                      }
                      className={cx(
                        "rounded border px-1.5 py-0.5 text-[10px]",
                        active
                          ? "border-indigo-500 bg-indigo-500/10 text-indigo-300"
                          : "border-slate-800 bg-slate-950/40 text-slate-500 hover:border-slate-700",
                      )}
                    >
                      {m.label}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
        <p className="mt-2 text-[10px] leading-snug text-slate-600">
          Fallback chain is tried in order when the model fails. Active mode: Auto switches
          and notifies, Ask pauses for your choice, Fail stops. No per-member chain or mode
          selected → the global Fallback policy / chain below applies. Click Save to apply.
        </p>
      </Section>

      {/* fallback mode */}
      <Section
        title="Fallback policy"
        hint="What happens when the current model errors"
        saved={savedKey === "fallback_mode"}
        onSave={() => save("fallback_mode")}
      >
        <div className="grid grid-cols-3 gap-1.5">
          {FALLBACK_MODES.map((m) => {
            const active = (settings.fallback_mode ?? "auto") === m.key;
            return (
              <button
                key={m.key}
                onClick={() => patch("fallback_mode", m.key)}
                className={cx(
                  "rounded-lg border px-2 py-2 text-left transition",
                  active
                    ? "border-indigo-500 bg-indigo-500/10"
                    : "border-slate-800 bg-slate-950/40 hover:border-slate-700",
                )}
              >
                <div
                  className={cx(
                    "text-xs font-semibold",
                    active ? "text-indigo-300" : "text-slate-400",
                  )}
                >
                  {m.label}
                </div>
                <div className="mt-0.5 text-[10px] leading-snug text-slate-600">{m.desc}</div>
              </button>
            );
          })}
        </div>
      </Section>

      {/* fallback chain */}
      <Section
        title="Fallback chain"
        hint="Tried in order when the primary model fails"
        saved={savedKey === "fallback_chain"}
        onSave={() => save("fallback_chain")}
      >
        <div className="mb-2 flex flex-wrap gap-1.5">
          {chain.length === 0 && (
            <span className="text-[11px] text-slate-600">No fallback models yet.</span>
          )}
          {chain.map((m, i) => (
            <span
              key={`${m}-${i}`}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-[11px] text-slate-300"
            >
              <span className="text-slate-600">{i + 1}.</span>
              {m}
              <button
                className="text-slate-600 hover:text-rose-400"
                onClick={() => patch("fallback_chain", chain.filter((_, j) => j !== i))}
              >
                ✕
              </button>
            </span>
          ))}
        </div>
        <div className="flex gap-1.5">
          <input
            list="model-hints"
            value={chainInput}
            onChange={(e) => setChainInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && chainInput.trim()) {
                patch("fallback_chain", [...chain, chainInput.trim()]);
                setChainInput("");
              }
            }}
            placeholder="anthropic/claude-haiku-4.5"
            className={cx(inputCls, "!text-xs")}
          />
          <Btn
            variant="ghost"
            className="!text-xs"
            disabled={!chainInput.trim()}
            onClick={() => {
              patch("fallback_chain", [...chain, chainInput.trim()]);
              setChainInput("");
            }}
          >
            Add
          </Btn>
        </div>
      </Section>

      {/* allowlist */}
      <div className="p-4">
        <div className="mb-2 text-xs font-bold uppercase tracking-wider text-slate-400">
          Allowlist
        </div>
        <p className="mb-2 text-[11px] text-slate-600">
          Actions matching these rules skip approval (created via “Always allow”).
        </p>
        {allowlist.length === 0 ? (
          <span className="text-[11px] text-slate-600">Nothing allowed yet — all gated.</span>
        ) : (
          <ul className="space-y-1.5">
            {allowlist.map((rule, i) => (
              <li
                key={`${rule.type}-${rule.pattern}-${i}`}
                className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/40 px-2.5 py-1.5"
              >
                <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-slate-400">
                  {rule.type}
                </span>
                <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-slate-300">
                  {rule.pattern}
                </span>
                <button
                  className="text-slate-600 hover:text-rose-400"
                  onClick={() =>
                    patch(
                      "allowlist",
                      allowlist.filter((_, j) => j !== i),
                    )
                  }
                >
                  ✕
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-2">
          <Btn variant="ghost" className="!w-full !text-xs" onClick={() => save("allowlist")}>
            Save allowlist
          </Btn>
        </div>

        {grants.length > 0 && (
          <div className="mt-4">
            <div className="mb-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Granted tools
            </div>
            <div className="flex flex-wrap gap-1.5">
              {grants.map((g) => (
                <span
                  key={g}
                  className="rounded-md border border-pink-900/60 bg-pink-950/30 px-2 py-1 font-mono text-[11px] text-pink-300"
                >
                  {g}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

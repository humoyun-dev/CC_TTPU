import { useState, type KeyboardEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Check, Pencil, X } from "lucide-react";
import { errorText } from "@/lib/api";
import { Input, Select, Textarea } from "@/components/ui/input";

export type EditKind =
  | { type: "text" | "date" | "email" | "url" }
  | { type: "number" }
  | { type: "textarea" }
  | { type: "select"; options: { value: string; label: string }[]; allowEmpty?: boolean };

/**
 * Joyida tahrirlash (qaror LG): qiymat + qalam; bosilganda o'sha joyda maydon.
 * Enter/✓ — saqlash, Esc/✕ — bekor. Xato maydon tagida qoladi (toast emas):
 * xodim nimani tuzatishni ko'rib turishi kerak.
 */
export function InlineEdit({
  display,
  value,
  kind,
  editable = true,
  label,
  hint,
  onSave,
}: {
  display: ReactNode;
  value: string;
  kind: EditKind;
  editable?: boolean;
  label: string;
  hint?: string;
  onSave: (v: string) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  if (!editable) return <>{display}</>;
  if (!editing)
    return (
      <span className="inline-flex items-center gap-1.5">
        {display}
        {/* Qalam DOIM ko'rinadi (xira): hover'da chiqadigan qalamni xodim topa olmadi va
            "tahrirlab bo'lmaydi" deb o'yladi; sensorli ekranda hover umuman yo'q. */}
        <button
          type="button"
          aria-label={`${t("edit.edit")}: ${label}`}
          className="text-muted-foreground/70 hover:text-foreground focus-visible:text-foreground"
          onClick={() => {
            setDraft(value);
            setErr("");
            setEditing(true);
          }}
        >
          <Pencil className="size-3.5" />
        </button>
      </span>
    );

  const save = async () => {
    setBusy(true);
    setErr("");
    try {
      await onSave(draft);
      setEditing(false);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const onKey = (e: KeyboardEvent) => {
    if (busy) return; // so'rov ketayotganda Esc uning xatosini yutib yubormasin
    if (e.key === "Escape") setEditing(false);
    if (e.key === "Enter" && kind.type !== "textarea") {
      e.preventDefault();
      void save();
    }
  };
  const common = { value: draft, autoFocus: true, disabled: busy, onKeyDown: onKey, "aria-label": label };
  const field =
    kind.type === "select" ? (
      <Select {...common} onChange={(e) => setDraft(e.target.value)}>
        {kind.allowEmpty && <option value="">—</option>}
        {kind.options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </Select>
    ) : kind.type === "textarea" ? (
      <Textarea {...common} rows={3} onChange={(e) => setDraft(e.target.value)} />
    ) : (
      <Input
        {...common}
        // Raqam — matn maydoni: `type=number` "3,5" ni bo'sh qator qilib qaytarardi va GPA o'chib ketardi.
        type={kind.type === "number" ? "text" : kind.type}
        inputMode={kind.type === "number" ? "decimal" : undefined}
        onChange={(e) => setDraft(e.target.value)}
      />
    );
  return (
    <span className="block space-y-1">
      <span className="flex items-center gap-1.5">
        {field}
        <button type="button" aria-label={t("edit.save")} disabled={busy} onClick={() => void save()}
          className="text-emerald-600 hover:text-emerald-700">
          <Check className="size-4" />
        </button>
        <button type="button" aria-label={t("edit.cancel")} disabled={busy} onClick={() => setEditing(false)}
          className="text-muted-foreground hover:text-foreground">
          <X className="size-4" />
        </button>
      </span>
      {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
      {err && <span className="block text-xs text-destructive">{err}</span>}
    </span>
  );
}

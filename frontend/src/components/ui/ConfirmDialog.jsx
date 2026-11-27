import React, { useEffect, useId, useRef } from 'react';
import { X } from 'lucide-react';

/**
 * Accessible native modal dialog wrapper using HTMLDialogElement.showModal().
 * Browser automatically handles inert background, focus trapping, Esc dismissal, and focus return.
 */
export default function ConfirmDialog({
  open,
  title,
  description,
  children,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  confirmVariant = 'primary', // primary | danger | success
  onConfirm,
  onClose,
  busy = false,
}) {
  const dialogRef = useRef(null);
  const titleId = useId();
  const descId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (open && !dialog.open) {
      dialog.returnValue = '';
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  const handleNativeClose = () => {
    const dialog = dialogRef.current;
    if (dialog) {
      dialog.returnValue = '';
    }
    onClose?.();
  };

  const confirmClasses =
    confirmVariant === 'danger'
      ? 'bg-rose-600 hover:bg-rose-500 text-white'
      : confirmVariant === 'success'
      ? 'bg-emerald-600 hover:bg-emerald-500 text-white'
      : 'bg-indigo-600 hover:bg-indigo-500 text-white';

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      aria-describedby={description ? descId : undefined}
      onClose={handleNativeClose}
      className="m-auto w-[min(92vw,34rem)] rounded-2xl bg-[#0D121D] border border-slate-700/80 text-slate-100 shadow-2xl p-0"
    >
      <div className="p-6 space-y-5">
        <div className="flex items-start justify-between gap-4">
          <div className="space-y-1">
            <h1 id={titleId} className="text-base font-semibold text-slate-100">
              {title}
            </h1>
            {description && (
              <p id={descId} className="text-xs text-slate-400">
                {description}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition-colors"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        {children && <div className="text-sm text-slate-300">{children}</div>}

        <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-slate-800/80">
          <button
            type="button"
            onClick={onClose}
            autoFocus={confirmVariant === 'danger'}
            disabled={busy}
            className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition-colors disabled:opacity-50"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className={`px-4 py-2 rounded-lg text-xs font-semibold transition-colors disabled:opacity-50 ${confirmClasses}`}
          >
            {busy ? 'Processing...' : confirmLabel}
          </button>
        </div>
      </div>
    </dialog>
  );
}

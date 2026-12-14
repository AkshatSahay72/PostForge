import React, { useEffect } from "react";
import { Drawer } from "vaul";

interface BottomSheetProps {
  open: boolean;
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}

export function BottomSheet({ open, title, onClose, children }: BottomSheetProps) {
  useEffect(() => {
    if (!open) return;
    const onPopState = () => onClose();
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [open, onClose]);

  return (
    <Drawer.Root open={open} onOpenChange={(isOpen) => !isOpen && onClose()}>
      <Drawer.Portal>
        <Drawer.Overlay className="sheet-backdrop" />
        <Drawer.Content className="bottom-sheet" aria-label={title}>
          <div className="sheet-handle-row" aria-hidden="true">
            <div className="sheet-handle" />
          </div>
          <div className="sheet-header">
            <Drawer.Title className="sheet-title">{title}</Drawer.Title>
            <Drawer.Close asChild>
              <button
                type="button"
                className="btn sheet-close-btn"
                aria-label={`Close ${title}`}
              >
                ✕
              </button>
            </Drawer.Close>
          </div>
          <div className="sheet-body">{children}</div>
        </Drawer.Content>
      </Drawer.Portal>
    </Drawer.Root>
  );
}

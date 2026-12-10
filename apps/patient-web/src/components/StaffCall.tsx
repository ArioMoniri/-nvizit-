"use client";
import { useState } from "react";
import { Button, Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { tr } from "@/i18n/tr";
import { Dialog } from "./Dialog";

/**
 * "Görevli çağır" on every patient screen. There is no staff-paging api, so it turns the screen into a
 * visible help sign (patient language plus a Turkish line for staff) and asks the patient to wave.
 */
export function StaffCall() {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="pw-textsize pw-staffcall glass-pill glass-interactive" aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <Icon name="bell" size={24} />
        {t.common.callStaff}
      </button>
      <Dialog open={open} title={t.common.callStaffTitle} onClose={() => setOpen(false)}>
        <p className="pw-lead">{t.common.callStaffBody}</p>
        <p className="pw-staffcall__sign" lang="tr" dir="ltr">
          {tr.staff.helpWanted}
        </p>
        <div className="pw-actions">
          <Button variant="primary" size="lg" onClick={() => setOpen(false)}>
            {t.common.callStaffBack}
          </Button>
        </div>
      </Dialog>
    </>
  );
}

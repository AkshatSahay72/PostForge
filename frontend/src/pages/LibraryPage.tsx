import * as Tabs from "@radix-ui/react-tabs";
import { useState } from "react";
import { PhotosPage } from "./PhotosPage";
import { TemplatesPage } from "./TemplatesPage";

export function LibraryPage({ initialTab = "photos" }: { initialTab?: "photos" | "templates" }) {
  const [tab, setTab] = useState<"photos" | "templates">(initialTab);

  return (
    <div className="page-container">
      <div className="page-header">
        <h1 className="page-title">Library</h1>
      </div>
      <Tabs.Root value={tab} onValueChange={(v) => setTab(v as "photos" | "templates")}>
        <Tabs.List className="tabs-list" aria-label="Library sections">
          <Tabs.Trigger value="photos" className="tab-trigger">
            Photos
          </Tabs.Trigger>
          <Tabs.Trigger value="templates" className="tab-trigger">
            Templates
          </Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="photos" style={{ outline: "none" }}>
          <PhotosPage embedded />
        </Tabs.Content>
        <Tabs.Content value="templates" style={{ outline: "none" }}>
          <TemplatesPage embedded />
        </Tabs.Content>
      </Tabs.Root>
    </div>
  );
}

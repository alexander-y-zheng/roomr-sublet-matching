import { useQuery } from "@tanstack/react-query";
import { Heart, X } from "lucide-react";
import { api, keys, type Photo, type TimelineStep, type TrustChain as Chain } from "../../api/client";
import { Avatar } from "../../design/Avatar";
import {
  Badge,
  NotVerifiedBadge,
  RealFactsBadge,
  SimulatedBadge,
  SourceBadge,
  StatusBadge,
  SyntheticBadge,
  UnverifiedExternalBadge,
  VerifiedBadge,
} from "../../design/Badge";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Chip } from "../../design/Chip";
import { EmptyState } from "../../design/EmptyState";
import { PhotoGallery } from "../../design/PhotoGallery";
import { Refusal } from "../../design/Refusal";
import { Tabs } from "../../design/Tabs";
import { Timeline } from "../../design/Timeline";
import { useToast } from "../../design/Toast";
import { TrustChain } from "../../design/TrustChain";
import { useHrefWith } from "../../session/url";
import "./DesignSheet.css";

const CAPTION =
  "In production: deed or management agreement, matched against city property records (assessing and registry of deeds). Simulated here, offline.";

const CHAIN: Chain = {
  caption: CAPTION,
  passed: false,
  steps: [
    { key: "owner", label: "Owner verified", status: "pass", detail: "Deed on file, matched to the city record (simulated)." },
    { key: "tenant", label: "Tenant confirmed by owner", status: "pending", detail: "Waiting for the landlord's approval." },
    { key: "student", label: "Student verified", status: "fail", detail: "School email check failed: use a school email." },
  ],
};

const STEPS: TimelineStep[] = [
  { label: "Matched", state: "done", at: "2026-12-08T09:00:00" },
  { label: "Proposed", state: "done", at: "2026-12-08T09:05:00" },
  { label: "Roommates approved", state: "current", at: null },
  { label: "Landlord approved", state: "todo", at: null },
  { label: "Signed", state: "todo", at: null },
];

/**
 * Every shell component with sample, synthetic data on one page (`?page=design`), for the visual
 * review of S4 and as a reference for the window sections. Not linked from the windows.
 */
export function DesignSheet() {
  const { push } = useToast();
  const back = useHrefWith({ page: null });
  const credits = useQuery({ queryKey: keys.photoCredits, queryFn: api.photoCredits });
  const photos: Photo[] = (["bedroom", "common", "neighborhood"] as const).flatMap((kind) => {
    const found = credits.data?.photos.find((p) => p.kind === kind);
    return found
      ? [
          {
            src: found.src,
            kind,
            label: found.neighborhood ? `Illustrative photo of ${found.neighborhood}` : "Illustrative photo · not this room",
            credit_id: found.id,
          },
        ]
      : [];
  });

  return (
    <div className="sheet">
      <Card>
        <a href={back} className="sheet__back">
          Back to the window
        </a>
        <h1>Roomr design sheet</h1>
        <p>Every shared component with synthetic sample data, for review.</p>
      </Card>

      <Card>
        <h2>Buttons</h2>
        <div className="sheet__row">
          <Button>Primary</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="danger">Danger</Button>
          <Button busy>Busy</Button>
          <Button size="sm" variant="secondary">
            Small
          </Button>
        </div>
        <div className="sheet__row">
          <Button size="lg" variant="secondary" icon={<X />}>
            Pass
          </Button>
          <Button size="lg" icon={<Heart />}>
            Like
          </Button>
        </div>
      </Card>

      <Card>
        <h2>Badges and chips</h2>
        <div className="sheet__row">
          <SyntheticBadge />
          <SyntheticBadge source="scraped" />
          <SimulatedBadge />
          <VerifiedBadge />
          <StatusBadge status="unverified" label="Not verified" />
          <NotVerifiedBadge />
          <UnverifiedExternalBadge />
          <RealFactsBadge />
          <SourceBadge name="Craigslist" />
          <Badge tone="sky">Learning</Badge>
        </div>
        <div className="sheet__row">
          <StatusBadge status="live" label="Live" />
          <StatusBadge status="pending_landlord" label="Waiting for landlord" />
          <StatusBadge status="blocked" label="Blocked" />
          <StatusBadge status="held" label="Held" />
        </div>
        <div className="sheet__row">
          <Chip kind="reason" size="lg">
            Covers your dates
          </Chip>
          <Chip kind="reason" size="lg">
            12 min to Kendall Square
          </Chip>
          <Chip kind="watchout" size="lg">
            Near the top of your budget
          </Chip>
          <Chip kind="cf" size="lg">
            Because you liked the room in Brighton
          </Chip>
          <Chip kind="flag">Price far below area median: possible scam</Chip>
          <Chip>Furnished</Chip>
          <Chip onToggle={() => undefined} pressed>
            In-unit laundry
          </Chip>
        </div>
      </Card>

      <div className="sheet__grid">
        <Card flush>
          <PhotoGallery photos={photos} neighborhood="Allston" />
          <div className="sheet__pad">
            <h2>Allston · $1,150</h2>
            <p>
              <SyntheticBadge source="scraped" />
            </p>
            <TrustChain chain={{ ...CHAIN, steps: CHAIN.steps.slice(0, 2) }} />
          </div>
        </Card>
        <Card flush>
          <PhotoGallery photos={[]} neighborhood="Jamaica Plain" />
          <div className="sheet__pad">
            <h2>No photo: RoomArt</h2>
            <div className="sheet__row">
              <Avatar name="Leo" />
              <Avatar name="Maya" />
              <Avatar name="Quinn" size="lg" />
            </div>
          </div>
        </Card>
      </div>

      <Card>
        <h2>Trust chain (all three steps)</h2>
        <TrustChain chain={CHAIN} />
      </Card>

      <Card>
        <h2>Timeline</h2>
        <h3 className="sheet__caption">In progress</h3>
        <Timeline steps={STEPS} />
        <h3 className="sheet__caption">Cancelled by a roommate</h3>
        <Timeline steps={STEPS.slice(0, 2)} cancelText="A roommate said no." />
      </Card>

      <Card>
        <h2>Refusal and empty state</h2>
        <Refusal message="This room is on hold." nextStep="Keep swiping: another subletter's deal is waiting for the landlord." />
        <EmptyState title="No rooms match yet" actions={<Button variant="secondary">Join waitlist</Button>}>
          <p>Widen your budget or commute, or join the waitlist.</p>
        </EmptyState>
      </Card>

      <Card>
        <h2>Tabs and toasts</h2>
        <Tabs tabs={[{ key: "one", label: "Swipe" }, { key: "two", label: "Likes you", count: 3 }, { key: "three", label: "Matches" }]} param="sheet_tab" label="Sample tabs">
          {(active) => <p>Open tab: {active}</p>}
        </Tabs>
        <div className="sheet__row">
          <Button variant="secondary" onClick={() => push({ title: "Northline approved your listing", kind: "notification" })}>
            Show a notification toast
          </Button>
          <Button variant="secondary" onClick={() => push({ title: "Loaded LIVE.", tone: "sage", kind: "result" })}>
            Show a result toast
          </Button>
        </div>
      </Card>
    </div>
  );
}

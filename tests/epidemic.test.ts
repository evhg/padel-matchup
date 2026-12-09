import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { REEL_MUSIC } from "@/lib/domain/reelChoices";

// The Epidemic Sound client, its Modal fetcher, and the reel host must agree on track names, licence gates,
// preview paths, and the Modal secret so a licensed track from Epidemic Sound plays cleanly in the reel and preview.
describe("Epidemic Sound Modal integration", () => {
  it("passes the client's own checks (scripts/highlights/test_epidemic.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_epidemic.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("wires fastreel.py track_of through epidemic.resolve_track with allow_trial=True for private reels", () => {
    const fastreel = readFileSync("scripts/highlights/modal/fastreel.py", "utf8");
    expect(fastreel).toContain("epidemic.resolve_track(name, ASSETS, TRACKS['bounce'], beat_of, duration, allow_trial=True)");
  });

  it("uses modal secret epidemic-secret and builds previews + auditions in scripts/highlights/modal/epidemic.py", () => {
    const worker = readFileSync("scripts/highlights/modal/epidemic.py", "utf8");
    expect(worker).toContain("modal.Secret.from_name('epidemic-secret')");
    expect(worker).toContain("preview=True");
    expect(worker).toContain("action == 'audition'");
    expect(worker).toContain("ep.audition_search");
  });

  it("keeps serve.py's MUSIC list in sync with REEL_MUSIC and serves previews plus /music/audition before /music/{track}", () => {
    const host = readFileSync("scripts/highlights/modal/serve.py", "utf8");
    const match = /MUSIC\s*=\s*\(([^)]+)\)/.exec(host);
    expect(match).not.toBeNull();
    const hostMusic = match![1]
      .split(",")
      .map((s) => s.trim().replace(/^['"]|['"]$/g, ""))
      .filter(Boolean);
    expect(hostMusic).toEqual([...REEL_MUSIC]);
    expect(host).toContain("path = f'/vol/assets/preview-{track}.m4a'");
    expect(host).toContain("trial_prev = f'/vol/assets/trial/preview-{track}.m4a'");
    expect(host.indexOf("@api.get('/music/audition')")).toBeGreaterThan(-1);
    expect(host.indexOf("@api.get('/music/audition')")).toBeLessThan(host.indexOf("@api.get('/music/{track}')"));
    expect(host.indexOf("@api.get('/music/audition/{slug}')")).toBeLessThan(host.indexOf("@api.get('/music/{track}')"));
  });
});

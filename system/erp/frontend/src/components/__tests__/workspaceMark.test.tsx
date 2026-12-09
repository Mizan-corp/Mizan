// @vitest-environment jsdom
// A surface inside a workspace shows that workspace's identity, never the platform's.
//
// The shell header, the collapsed rail and the workspace sign-in page used to draw Mizan's mark
// whether or not the workspace had a logo, so a customer's own workspace was branded as Mizan.
// They now draw the workspace's uploaded logo, or its initial, and Mizan's mark stays on the
// platform admin and on the platform sign-in where there is no workspace at all.
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { WorkspaceMark } from "@/components/WorkspaceMark";

const read = (path: string) => readFileSync(resolve(__dirname, path), "utf8");

afterEach(cleanup);

describe("the workspace mark", () => {
  it("draws the logo its owner uploaded", () => {
    render(<WorkspaceMark name="مخبز السنابل" logoUrl="/files/logo/abc.png" />);
    const mark = screen.getByTestId("workspace-mark");
    expect(mark.tagName).toBe("IMG");
    expect(mark.getAttribute("src")).toBe("/files/logo/abc.png");
    expect(mark.getAttribute("alt")).toBe("مخبز السنابل");
  });

  it("falls back to the workspace's initial, not to a platform mark", () => {
    render(<WorkspaceMark name="مخبز السنابل" />);
    const mark = screen.getByTestId("workspace-mark");
    expect(mark.tagName).toBe("SPAN");
    expect(mark.textContent).toBe("م");
    expect(mark.getAttribute("aria-label")).toBe("مخبز السنابل");
  });

  it("falls back to the initial when the stored logo no longer loads", () => {
    render(<WorkspaceMark name="Sanabel" logoUrl="/files/logo/gone.png" />);
    fireEvent.error(screen.getByTestId("workspace-mark"));
    expect(screen.getByTestId("workspace-mark").textContent).toBe("S");
  });
});

describe("tenant surfaces", () => {
  it("never draw the Mizan mark in the shell", () => {
    const shell = read("../AppShell.tsx");
    expect(shell).not.toContain("MizanLogo");
    expect(shell).toContain("WorkspaceMark");
  });

  it("draw the workspace mark on the workspace sign-in page, and Mizan's only without a workspace", () => {
    const login = read("../../platform/core/screens/LoginPage.tsx");
    expect(login).toContain("WorkspaceMark");
    // Every remaining use of the platform mark sits in a branch for "no workspace at all"
    // (the platform's own sign-in), and the powered-by line is words only.
    const lines = login.split("\n");
    const markLines = lines.filter((line) => line.includes("<MizanLogo"));
    expect(markLines.length).toBe(2);
    for (const line of markLines) {
      const at = lines.indexOf(line);
      const above = lines.slice(Math.max(0, at - 8), at).join("\n");
      expect(above).toContain(") : (");
    }
  });
});

// @vitest-environment jsdom
// What one person loaded isn't shown to the next one who signs in on the same page: the answers stayed
// in memory after signing out, and a fresh enough one was shown without asking the server.
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { useAuth } from "@/stores/auth";
import { forgetOnUserChange, queryClient } from "./queryClient";

const user = (id: string) => ({ id, username: id, permissions: [] }) as never;
let stop = () => {};
beforeEach(() => { useAuth.setState({ token: "t", user: user("u1") } as never); stop = forgetOnUserChange(); queryClient.setQueryData(["website", "customers"], ["سارة"]); });
afterEach(() => { stop(); queryClient.clear(); useAuth.getState().logout(); });
const kept = () => queryClient.getQueryData(["website", "customers"]);

describe("the loaded data", () => {
  it("goes when the person signs out, or their session ends", () => {
    useAuth.getState().logout();
    expect(kept()).toBeUndefined();
  });
  it("goes when another person signs in without a sign-out between", () => {
    useAuth.getState().setUser(user("u2"));
    expect(kept()).toBeUndefined();
  });
  it("stays when the same person's details are read again", () => {
    useAuth.getState().setUser({ ...(user("u1") as object), full_name: "عمر" } as never);
    expect(kept()).toEqual(["سارة"]);
  });
});

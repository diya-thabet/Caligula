import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setUser } from "../api/user";
import { renderAt } from "../test/render";
import { fakeApi, live, views } from "../test/server";

describe("the home page", () => {
  it("says why a new case cannot be opened when the server has no model", async () => {
    setUser("Amira");
    fakeApi();
    renderAt("/");
    expect(await screen.findByText(/No model is configured on the server/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Open case/ })).toBeDisabled();
  });

  it("lists what waits for a person, linked to where it is decided", async () => {
    fakeApi(undefined, {
      "/approvals": [
        { case_id: "C-PLAN", case_title: "t", ...live["C-PLAN"][""].pending_approvals[0] },
        { case_id: views["/cases"][0].id, case_title: "t", ...views["/approvals"][0] },
      ],
    });
    renderAt("/");
    const table = (await screen.findByRole("heading", { name: /Needs attention/ })).parentElement!;
    const links = await within(table).findAllByRole("link");
    expect(links.map((l) => l.getAttribute("href"))).toEqual([
      "/cases/C-PLAN/plan", `/cases/${views["/cases"][0].id}/casefile`]);
    expect(table).toHaveTextContent("Plan approval");
    expect(table).toHaveTextContent("Sign-off");
  });

  it("allows opening a case from attached documents and displays per-file rejections clearly", async () => {
    setUser("Amira");
    const { writes } = fakeApi(
      () => ({
        status: 422,
        body: {
          detail: "cake.txt: unrelated",
          errors: [{ filename: "cake.txt", code: "unrelated_to_claim", detail: "document shares no entities with claim" }],
        },
      }),
      { "/health": { status: "ok", can_investigate: true, cases: 1 } },
    );
    const user = userEvent.setup();
    renderAt("/");
    const input = await screen.findByLabelText("Attach documents");
    await waitFor(() => expect(input).toBeEnabled());
    const file = new File(["Chocolate cake recipe"], "cake.txt", { type: "text/plain" });
    await user.upload(input, file);
    expect(screen.getByText("cake.txt")).toBeInTheDocument();
    const submit = screen.getByRole("button", { name: /Open case/ });
    expect(submit).toBeEnabled();
    await user.click(submit);
    await waitFor(() => expect(writes[0]?.path).toBe("/cases/with-attachments"));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Attachment rejected");
    expect(alert).toHaveTextContent("unrelated to claim");
    expect(alert).toHaveTextContent("document shares no entities with claim");
  });
});

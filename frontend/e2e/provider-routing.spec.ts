import { expect, test } from "@playwright/test";
import { setup, openConversation } from "./support/research";

test("provider limit requires fresh named consent and manual selection remains fixed", async ({page,baseURL,request}) => {
  test.skip(baseURL !== "http://127.0.0.1:43300" || !process.env.DOCUMIND_ROUTING_FIXTURE);
  expect(await (await request.get("http://127.0.0.1:48300/routing-test-only")).json()).toEqual({simulated:true});
  await setup(page);
  await openConversation(page);
  await page.locator(".researchOptions summary").click();
  const provider = page.getByRole("combobox",{name:"Provider",exact:true});
  await expect(provider).toHaveValue("auto");
  const question = page.getByLabel("Ask your documents");
  await question.fill("Compare the selected procedures.");
  const send = page.getByRole("button",{name:"Send question"});
  const approval = page.getByLabel("Cloud approval");
  const requests: string[] = [];
  page.on("request",req=>{
    if(req.method()==="POST" && req.url().endsWith("/chat") && req.postDataJSON().allow_cloud)
      requests.push(req.postDataJSON().cloud_providers[0]);
  });
  await send.click();
  await expect(approval).toContainText("Allow OpenAI");
  expect(requests).toEqual([]);
  const first = page.waitForResponse(r=>r.url().endsWith("/chat") && r.request().method()==="POST");
  await approval.getByText("Approve research").click();
  const response = await first;
  expect((await response.json()).execution_trace).toMatchObject({provider:"openai",outcome:"rate_limited",provider_calls:1});
  await expect(question).toHaveValue("Compare the selected procedures.");
  const fresh = page.waitForResponse(r=>r.url().endsWith("/research-approval") && r.request().method()==="POST");
  await send.click();
  await expect(approval).toContainText("Allow Groq");
  expect((await fresh).request().postDataJSON().request_id).not.toBe(response.request().postDataJSON().request_id);
  await approval.getByText("Decline research").click();
  await expect(provider).toBeEnabled();
  await provider.selectOption("openai");
  await question.fill("Compare the selected procedures again.");
  await send.click();
  await expect(approval).toContainText("Allow OpenAI");
  await approval.getByText("Decline research").click();
  await expect(provider).toBeEnabled();
  expect(requests).toEqual(["openai"]);
});

import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import createClient from "openapi-fetch";
import type { paths, components } from "./schema.d.ts";

const client = createClient<paths>({
  baseUrl: process.env.PIXMELD_URL ?? "http://127.0.0.1:8000",
  headers: process.env.PIXMELD_TEST_KEY ? {Authorization: "Bearer " + process.env.PIXMELD_TEST_KEY} : {},
});
const recipe: components["schemas"]["Recipe"] = {
  version: 1, operations: [{op:"resize", width:64}], output:{format:"auto"},
};
const file = new Blob([new Uint8Array(await readFile(process.argv[2]))]);
const submission = await client.POST("/v1/jobs", {
  body:{file:"fixture",recipe:JSON.stringify(recipe)},
  bodySerializer(body) {
    const form = new FormData();
    form.set("file", file, "fixture.jpg");
    form.set("recipe", body.recipe as string);
    return form;
  }
});
assert.equal(submission.response.status,202);
assert.ok(submission.data);
const params = {path:{key:submission.data.id}};
for (let i=0;i<200;i++){
  const status=await client.GET("/v1/jobs/{key}",{params});
  assert.ok(status.data);
  assert.notEqual(status.data.state,"failed",status.data.error ?? "");
  if(status.data.state==="succeeded") break;
  await new Promise(resolve=>setTimeout(resolve,100));
}
const result=await client.GET("/v1/jobs/{key}/result",{params,parseAs:"arrayBuffer"});
assert.equal(result.response.status,200);
assert.equal(result.response.headers.get("content-type"),"image/jpeg");
assert.ok(result.data);
assert.deepEqual([...new Uint8Array(result.data).slice(0,2)],[255,216]);

// A named task accepts multipart data without constructing a Recipe.
const named = await client.POST("/v1/images/thumbnail", {
  body:{file:"fixture",options:JSON.stringify({width:64,height:64}),output:JSON.stringify({format:"jpeg"})},
  bodySerializer(body) {
    const form=new FormData();
    form.set("file",file,"fixture.jpg");
    form.set("options",body.options as string);
    form.set("output",body.output as string);
    return form;
  },
  parseAs:"arrayBuffer"
});
assert.equal(named.response.status,200);
assert.equal(named.response.headers.get("content-type"),"image/jpeg");
assert.ok(named.data);
assert.deepEqual([...new Uint8Array(named.data).slice(0,2)],[255,216]);

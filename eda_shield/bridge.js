// Trusted, fixed CLI bridge. No proposal text or executable code is interpolated here.
const a = __CLI__.args;
const project = await eda.dmt_Project.getCurrentProjectInfo();
const present = project?.data?.some(b => b.schematic?.name === a.schematic &&
    b.schematic.page?.some(p => p.uuid === a.uuid));
if (a.step === "probe") return !!present;
if (!present || !project.uuid) throw Error("wrong project");
if (a.step === "open") {
    const tab = await eda.dmt_EditorControl.openDocument(a.uuid);
    return !!tab && !!(await eda.dmt_EditorControl.waitForDocumentReady(tab, 30000));
}
const source = eda.sch_SourcePrimitiveComponent;
const address = ref => ({projectId: project.uuid, schematicName: a.schematic,
    pageName: a.page, primitiveId: a.refs[ref]});
async function fetchPart(ref) {
    const r = await source.get(address(ref));
    if (!r.ok || r.value.primitiveId !== a.refs[ref] || r.value.designator !== ref)
        throw Error("source mismatch");
    return r.value;
}
switch (a.step) {
case "parts": {
    const parts = {};
    for (const ref of Object.keys(a.refs)) parts[ref] = await fetchPart(ref);
    return parts;
}
case "net":
    return JSON.parse(await eda.sch_Netlist.getNetlist("JLCEDA"));
case "bom":
    return await (await eda.sch_ManufactureData.getBomFile("review","csv")).text();
case "write": {
    const done = [];
    for (const c of a.changes) {
        const before = await fetchPart(c.ref);
        const old = before.properties;
        if (old.Value !== c.value || old["Supplier Part"] !== c.sku ||
                old.Device !== c.device || old.Footprint !== c.footprint)
            throw Error("changed part");
        let result;
        if (c.op === "renumber") {
            result = await source.update({...address(c.ref), designator: c.number});
        } else if (c.op === "replace") {
            result = await source.replace({...address(c.ref), libraryUuid: c.library, name: c.name});
        } else throw Error("unsupported operation");
        if (!result.ok || result.value?.primitiveId !== a.refs[c.ref] ||
                result.value?.designator !== (c.number || c.ref)) throw Error("write failed");
        done.push(c.ref);
    }
    return done;
}
case "persist": {
    const disk = await eda.sch_SourceDocument.waitForPersistReady(
        {projectId: project.uuid, timeoutMs: 20000});
    const docs = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 20000});
    return [!!(disk.ok && !disk.value.notApplicable && !disk.value.pendingDocs?.length), !!docs.ok];
}
default:
    throw Error("unknown step");
}

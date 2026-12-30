# How to write a requirement in ECLIPSE

This convention combines three references:
- **INCOSE Guide to Writing Requirements v4** for the wording.
- **ISO/IEC/IEEE 29148** for the structure of the statement.
- **OMG SysML v2.0** for the model.

A requirement that follows it scores **10/10** on the completeness score. It can also be checked automatically after a DES run.

## 1. The statement

Use this pattern:

> **[Subject] shall [action] [measurable criterion + unit] [condition / time base].**
>
> *The regolith rover shall consume no more than 5 kWh of energy per delivery trip.*

The statement must follow these rules:

- **Use "shall" or "must".** "Should", "may" and "will" are not binding.
- **Write one requirement per statement.** If the sentence lists several functions ("landing, refueling and launch"), split it.
- **Give a value and an SI unit.** Do not use vague terms: *required*, *sufficient*, *adequate*, *as appropriate*, *etc.*
- **State the time base** for any performance quantity: *per trip*, *per batch*, *per hour*, *over the mission*.
- **Name a real subject.** The subject is a module or the whole system (LSP1), not "the subsystem".
- **Say what, not how.** Do not describe a design solution, unless that solution is the requirement itself.
- **Make sure it does not contradict another requirement** on the same quantity. The add form flags a requirement that constrains the same attribute.

## 2. The SysML v2 model

Write each requirement inside the `MissionRequirements` package (level 1) or the `SubsystemRequirements` package (levels 2 and 3):

```sysml
requirement <LSP1_8_1> 'Maximum Habitat Continuous Power' {
    doc /* The habitation module shall maintain a continuous electrical power
           consumption less than or equal to 5 kW during surface operations. */
    subject habitationModule :> LSP1.HabitationModule;
    require constraint { habitationModule.constantPowerRate <= 5 [kW] }
    @ModelingMetadata::StatusInfo { originator = "NASA"; status = ModelingMetadata::StatusKind::open; }
    @ModelingMetadata::Rationale { text = "Habitat share of the 100 kW power budget"; }
}
```

Each part of a requirement has its place in the model:

| Element | Where it goes |
|---|---|
| ID and name | `requirement <ID> 'Name'`. IDs are `M_LSP1_nnn` (mission), `LSP1_n` (subsystem) and `LSP1_n_m` (detailed). |
| Statement | `doc /* … */`, the exact sentence from section 1 |
| Subject | `subject x :> LSP1.<Module>;` (or `:> LSP1` for the whole system) |
| Criterion and unit | `require constraint { x.<attribute> <op> <value> [unit] }` on an **attribute that exists in the module**. Units use the symbols of the SysML v2 SI library: `kW`, `kW*h` (not kWh), `kg`, `kg/h`, `km`, `h`, `d` (day), `'°'` (quoted). |
| Condition (optional) | `assume constraint { … }` |
| Parent | Nest the detailed requirement in its subsystem requirement. Link a subsystem requirement to the mission requirement it comes from with a `#derivation connection`. |
| Allocation | `satisfy requirement <test> :> <Parent>::<ID>;` in the responsible part |
| Verification | a `verification <Module>_<ID>_Verification { … verify <ref> … }` case |
| Source and status | `@ModelingMetadata::StatusInfo { originator = "…"; status = … }` |
| Rationale | `@ModelingMetadata::Rationale { text = "…"; }` |

**The "Add a requirement" form writes this block for you**, together with the `satisfy` link and the verification case. Use it rather than editing the SysML by hand.

## 3. Making it checkable after the DES

After each run, the DES publishes its values **under the names of the SysML model** (`RegolithRover.batteryCharge`). The checker compares `module.attribute <op> value` with the published value of the same name, and with nothing else. It never uses the value written in the SysML, which is often an initial value.

**The statement tells the checker which value counts:**

| The quantity is… | Write | Value checked |
|---|---|---|
| a total (energy, distance, mass) | *per trip*, *per delivery mission* | worst completed round trip |
| | *per cycle*, *per batch* | worst processing cycle |
| | *during a 10 hour period*, *per day* | worst period of that length |
| | *during a mission simulation* | total over the run |
| a level (battery charge, stored LOX) | *maintain*, *keep*, *at all times* | worst value of the run |
| | *during a mission simulation* | value at the end of the run |
| a design value (capacity, rate) | nothing special | the value the DES ran with |

If a total has no time base, the total over the run is used. If a level has none and the verdict depends on it, the verdict is *inconclusive*.

The subject sets how several copies of a module are handled:

- **Subject is a module:** every copy must meet the requirement. The verdict is the worst copy.
- **Subject is the system (LSP1):** one value for the whole system.

**A quantity the DES does not simulate is never passed.** The verdict is *inconclusive*, with the reason: verify it by analysis, inspection or test. The add form tells you before you submit. To make a new quantity checkable, declare it in `SYSML_ATTRIBUTES` in its DES class, then run `python -m S24.DES_pipeline_version.sysml_results --write`.

## 4. Checklist

- [ ] "shall"/"must", one requirement, no vague terms
- [ ] value, SI unit and time base
- [ ] subject = a module or LSP1
- [ ] criterion on an existing attribute of that module
- [ ] parent (and `derive` link to a mission requirement, if any)
- [ ] `satisfy` link and verification case
- [ ] source, status and rationale
- [ ] no duplicate or conflict (the add form checks this)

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

**The verification method tells the checker where to find the evidence:**

| Method | Evidence | Example |
|---|---|---|
| Inspection / analysis of a design value | the value the DES ran with | `batteryCapacity >= 100 [kW*h]` |
| Analysis or test by simulation | a DES result | energy per trip, distance, LOX produced |
| Demonstration / review | a person's signed-off review | landing site location |

The subject sets how the checker handles several copies of a module:

- **Subject is a module:** every copy must meet the requirement. The verdict is the worst copy (for example, 2 regolith rovers give 2 checks).
- **Subject is the system (LSP1):** the checker uses the total over all copies.

**A performance requirement can only be checked if the DES produces its attribute, with the same time base.** If no output of the simulation exists yet (for example `energyPerTrip`), the verdict is *inconclusive*. In that case, add the output to the DES before relying on the requirement.

## 4. Checklist

- [ ] "shall"/"must", one requirement, no vague terms
- [ ] value, SI unit and time base
- [ ] subject = a module or LSP1
- [ ] criterion on an existing attribute of that module
- [ ] parent (and `derive` link to a mission requirement, if any)
- [ ] `satisfy` link and verification case
- [ ] source, status and rationale
- [ ] no duplicate or conflict (the add form checks this)

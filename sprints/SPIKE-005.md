# SPIKE-005 — Food Log Photos

**Status:** Proposed

**Classification:** Platform Capability Investigation

**Phase:** Phase 3 — Local Services And Platform Operations

**Created:** 2026-12-21

**Depends On:** [SPRINT-025](SPRINT-025.md) (food log service and connector).

---

## Owner intent recorded for this document

The owner's initial food log specification included photos; they were left out
of Sprint 025 so the 14-day log could start sooner. The owner asks
(2026-12-21) that:

1. photos are kept in one fixed folder on the NAS;
2. the assistant sends them there from the chat, without a second step;
3. each day has its own folder, created when the owner says "hoy es un nuevo
   día", with the information of that day.

## Objective

Find a reliable way for a photo sent in the assistant's phone chat to reach
the platform, and define the scope of the Sprint that builds it.

## Questions to answer

1. **Can the assistant send the photo?** The upload itself is a
   `multipart/form-data` request (owner, 2026-12-21). A connector tool only
   carries JSON, so the question is who makes that request. Try from the
   phone, in this order, with synthetic photos:
   - the tool returns a one-time upload address that expires in minutes, and
     the assistant's code execution environment sends the file there. Check
     that the environment holds the photo and may reach the domain;
   - the tool receives the image inside its JSON, as base64.

   A way is reliable when the file arrives readable and complete in at least
   9 of 10 attempts. Record the size limits and the time of each one.
2. **If it cannot, what is the least effort for the owner?** Compare, by steps
   on the phone and by failures over the same photos:
   - the same one-time upload address, opened by the owner to choose the photo;
   - a phone shortcut from the share menu, with a token that only uploads;
   - automatic upload of one album through Nextcloud, matched by time.
3. **Folder and day.** One folder per active day, `AAAA/MM/AAAA-MM-DD/`:
   - what it holds besides photos, and whether the day's summary is written
     when the day closes, also when it changes by itself at 04:00;
   - where a photo goes when its meal is moved to another day;
   - what happens when a file is deleted or moved from Nextcloud.
4. **Link to the meal.** How a photo is tied to its entries, and how the
   assistant later says that a meal has one.
5. **Privacy.** Location and device data are removed before a photo is
   stored, whatever way it arrives. Who can see the folder in Nextcloud.
6. **Capacity and backup.** Expected size per month, the size and type limits
   of an upload, and which backup covers the folder.

## Constraints during the Spike

- Synthetic photos only: no photo of the owner, of other people or of real
  meals.
- The running food log and its database are not changed. The test tool is a
  separate, disposable service with its own token, deleted at the end.
- MariaDB stays the source of truth; the folder holds only files and copies.
- An upload is a new way to write from the Internet: any candidate accepts
  only images, limits their size and count, and never runs or serves them
  publicly.

## Deliverable and timebox

Timebox: 1 working day.

A findings section with an answer to each question, the comparison of
question 2, and one recommendation with the scope of its Sprint, or the reason
not to build it.

## Findings

To be completed by the team.

# Profile editing

This is the low-level contract for a player's editable profile fields. The
implementation lives in `profiles/forms.py`, `profiles/models.py`, and
`profiles/views.py`.

## Who may edit

- A signed-in user may edit only their own profile. Editing another user's
  profile returns 403.
- Email, account verification, active status, and roles are not editable here.
- The profile page shows the N number and NetID only to the profile owner.

## Editable fields

| Field | Required | Validation and storage rule |
|---|---:|---|
| First name | Yes | Trim surrounding whitespace; at most 150 characters. |
| Last name | Yes | Trim surrounding whitespace; at most 150 characters. |
| N number | Yes | Trim and uppercase; exactly `N` followed by 8 digits. It is not unique because PlayNYU cannot verify who owns an N number. |
| NetID | Yes | Trim and lowercase; one or more letters followed by one or more digits. It is unique. An active account whose email is `<netid>@nyu.edu` owns that NetID; another user cannot claim it. Its owner may reclaim it, which clears the value from another profile. |
| Show me on leaderboards | Yes (defaults to on) | Boolean opt-out. When off, the player is omitted from player leaderboards. |

## Save behavior

The form validates all values before writing. On success, the user's first and
last names and the profile row are saved in one database transaction, then the
user is redirected to their profile. A rejected form shows field errors and
saves nothing. Profile creation uses the same editable fields and validation.

## Wiki E1-2 text

The E1-2 Wiki story should match this contract: a verified player edits their
first and last name, N number, NetID, and leaderboard visibility on their own
profile. Names are required and at most 150 characters. N number is required
and must be `N` plus 8 digits; it is not unique. NetID is required, normalized
to lowercase, and must be letters followed by digits; it is unique and reserved
for the active account with the matching NYU email. Email, account status, and
roles cannot be edited. N number and NetID are visible only to the profile
owner. Invalid changes are not saved; a successful update returns the player to
their profile.

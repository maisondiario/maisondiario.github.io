# Instagram queue

One `.yml` file per post. Claude drafts them with `status: draft`; once Jamie
approves, the status becomes `approved`, and the publisher workflow posts it
at `publish_at` (Europe/London) and marks it `posted`. Images live in
`/assets/ig/` as JPEGs cropped between 4:5 and 1.91:1.

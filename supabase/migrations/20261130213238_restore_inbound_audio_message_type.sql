-- Re-enable Feature 022 audio inbound messages after
-- 20261118192807_revert_inbound_audio_message_type rolled the CHECKs back.
-- GitHub "revert of the revert" only deleted that SQL file from the repo;
-- it did not undo the already-applied live schema change.

ALTER TABLE inbound_messages
    DROP CONSTRAINT IF EXISTS inbound_messages_message_type_check;

ALTER TABLE inbound_messages
    ADD CONSTRAINT inbound_messages_message_type_check
    CHECK (message_type IN ('text', 'image', 'audio'));

ALTER TABLE failure_retry_anchors
    DROP CONSTRAINT IF EXISTS failure_retry_anchors_failure_kind_check;

ALTER TABLE failure_retry_anchors
    ADD CONSTRAINT failure_retry_anchors_failure_kind_check
    CHECK (failure_kind IN ('processing_error', 'image_fetch_error', 'audio_fetch_error'));

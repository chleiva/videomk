import Foundation

/// The body of `POST /videos/generate` (pure, so it is unit-tested: LookAwareOptionsTests). It sends what the options hold; which options APPLY to the chosen look is decided
/// before, by `OptionsRules.forRequest` (a hidden or ignored choice never gets here).
public enum GenerateBody {
    public static func fields(prompt: String, clientRequestID: String, options: CreateOptions, media: [String], mediaMeta: [String: PhotoMeta], libraryMedia: [String], libraryChoices: [String: LibraryChoice], brief: [String: String]?, deck: String?, sendMinutes: Bool, dictationIDs: [String], videoAssets: [String], priceToken: String? = nil, documents: [DocRef] = []) -> [String: Any] {
        var fields: [String: Any] = ["client_request_id": clientRequestID]
        // a presentation: the prompt is optional (who it is for) and the length is only sent when the person chose one (absent: the deck's own, charged exactly that)
        // a background wish is asked for in words: the server's own phrase goes at the end of the description (docs/CREATE_API.md "Looks"); OptionsRules.forRequest already left it out when
        // something of the person's own is attached
        let wish = deck == nil && documents.isEmpty && media.isEmpty && libraryMedia.isEmpty && videoAssets.isEmpty ? options.backgroundWish : nil
        if (deck == nil && documents.isEmpty) || Brief.isValid(prompt) { fields["prompt"] = String(Brief.normalized([prompt, wish].compactMap { $0 }.joined(separator: " ")).prefix(Brief.maxLength)) }
        if sendMinutes { fields["target_minutes"] = options.autoLength == true && deck == nil ? "auto" : options.minutes }   // R283: Auto is resolved by the server with the function the quote used; the price token below binds the number the person saw
        if let deck { fields["deck"] = deck }
        if !documents.isEmpty { fields["documents"] = documents.map(\.json) }      // R408: the attached text: id, role and the person's mode (auto lets the server decide); the same field the quote and the review carry, so the price token binds
        if !media.isEmpty { fields["media"] = media }
        // photos and videos of My media: an id, or {id, start, sound} for a video whose 5 seconds and sound were chosen (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6)
        if !libraryMedia.isEmpty {
            fields["library_media"] = LibraryMediaRequests.entries(libraryMedia, choices: libraryChoices)
            fields["prepare_after_create"] = true      // R192: the server prepares a My media video AFTER it has accepted this request (an older server ignores the field and answers 409 for one it has not prepared)
        }
        let meta = mediaMeta.filter { media.contains($0.key) && !$0.value.isEmpty }.mapValues(\.json).filter { !$0.value.isEmpty }
        if !meta.isEmpty { fields["media_meta"] = meta }
        if let look = options.look { fields["theme"] = look.rawValue }
        fields.merge(options.lookChoice.fields) { _, new in new }     // look, cast, extras: nothing at all for Auto
        if let backdrop = options.backdrop?.requestValue { fields["backdrop"] = backdrop }      // R485: the Background picture; nothing for Automatic
        if let v2 = options.v2 { fields.merge(v2.fields()) { _, new in new } }      // R363: ingredients, sketch_style, music off, cutout, layout: only what the person chose (the request is already send-ready)
        if let extras = options.extras { fields.merge(extras.fields()) { _, new in new } }      // brand off, voice, music mood/track, pace, script mode, web address: only what applies
        if options.coldOpen == true { fields["cold_open"] = true }   // R333: sent only when on, never false
        if !options.captions { fields["captions"] = false }   // on is the server default: only the choice to turn them off is sent
        fields["platform"] = options.platform; fields["aspect"] = options.aspect; fields["resolution"] = options.resolution
        if options.language != "auto" { fields["language"] = options.language }
        // R194: "Only use my media", sent explicitly (true or false) whenever the toggle was shown; nothing when nothing of the person's own is in the request
        if let own = options.ownMediaOnly, !media.isEmpty || !libraryMedia.isEmpty || !videoAssets.isEmpty { fields["own_media_only"] = own }
        if let brief, !brief.isEmpty { fields["brief"] = brief }
        // the person's own ready video clips (docs/VIDEO_UPLOAD_2026-11-28.md): ids only, ready ones only (the server checks the plan's limit)
        if !videoAssets.isEmpty { fields["video_assets"] = videoAssets }
        // R252: the price the person was shown; Create charges at most this (a changed request that costs more answers 409 price_changed). Only a real token is sent.
        if let priceToken, !priceToken.isEmpty, priceToken.count <= 600 { fields["price_token"] = priceToken }
        if !dictationIDs.isEmpty { fields["dictation_ids"] = Array(dictationIDs.suffix(DictationIDs.maximum)) }   // the Better dictation clips behind this prompt: their cost is recorded on the video
        // Templates (R387): the template and ONLY the settings the person changed; what the template sets is filled in by the server (the same expansion as the quote and the request check, so the price token binds)
        if let template = options.template { fields = TemplateRules.shape(fields, template, fields: TemplateFields(options, hasMedia: !media.isEmpty || !libraryMedia.isEmpty || !videoAssets.isEmpty)) }
        return fields
    }
}

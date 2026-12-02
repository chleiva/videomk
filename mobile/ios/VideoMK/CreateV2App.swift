import Foundation
import VideoMKCore

/// R362 / R363: the app side of the flag `create_settings_v2` (the rules are `CreateV2Flag` in VideoMKCore). Release builds: OFF. Debug builds: ON. The hidden developer setting (seven taps on the
/// version row of Settings) flips it and keeps the choice on this phone; it takes effect the next time Create opens. In a debug build `VMK_CREATE_V2=0|1` wins, and under XCTest or a UI-test launch (`VMK_DEBUG_RESET`) the default is OFF (the existing UI tests expect the old pills).
enum CreateV2App {
    static var debugBuild: Bool {
        #if DEBUG
        true
        #else
        false
        #endif
    }

    /// The build setting `VMK_CREATE_V2_DEFAULT` (Info.plist key `VMKCreateV2Default`): YES in QA builds (Debug, Beta/TestFlight), NO in a plain Release build. The person's own switch (seven taps) still wins.
    static var buildDefault: Bool { buildDefault(Bundle.main.object(forInfoDictionaryKey: "VMKCreateV2Default") as? String) }
    static func buildDefault(_ value: String?) -> Bool { value?.trimmingCharacters(in: .whitespaces).uppercased() == "YES" }

    static var isOn: Bool {
        #if DEBUG
        let env = ProcessInfo.processInfo.environment
        if let v = env["VMK_CREATE_V2"] { return v == "1" }
        if env["XCTestConfigurationFilePath"] != nil || env["VMK_DEBUG_RESET"] != nil { return false }      // the existing UI tests (all set VMK_DEBUG_RESET) drive the pills: they opt in to the redesign with VMK_CREATE_V2=1
        #endif
        return CreateV2Flag.isOn(debugBuild: debugBuild || buildDefault)
    }
}

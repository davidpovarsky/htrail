import Foundation

/// What an app or website is mostly used for. Apps get it from their App Store
/// genre; websites have no such source, so the person adding one can choose it.
enum PurelineContentType: String, CaseIterable, Identifiable {
    case social, video, games, music, news, learning, tools, other
    var id: Self { self }

    init(storeGenre: Int?) {
        switch storeGenre {
        case 6005: self = .social
        case 6008, 6016: self = .video
        case 6014: self = .games
        case 6011: self = .music
        case 6009, 6021: self = .news
        case 6006, 6017, 6018: self = .learning
        case 6000, 6002, 6007, 6015, 6026: self = .tools
        default: self = .other
        }
    }

    var title: String {
        switch self {
        case .social: PurelineL10n.text("Messages and social networks")
        case .video: PurelineL10n.text("Videos and photos")
        case .games: PurelineL10n.text("Games")
        case .music: PurelineL10n.text("Music")
        case .news: PurelineL10n.text("News")
        case .learning: PurelineL10n.text("Learning and books")
        case .tools: PurelineL10n.text("Internet and tools")
        case .other: PurelineL10n.text("Other")
        }
    }
}

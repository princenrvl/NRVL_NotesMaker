// The Mac app: one window around the page that the bundled server (Resources/server) shows.
// Built by mac/build.sh.
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>

@interface App : NSObject <NSApplicationDelegate, NSWindowDelegate, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate>
@end

@implementation App {
    NSWindow *window;
    WKWebView *web;
    NSTask *server;
    NSPipe *alive;  // the server stops when this closes, so it never outlives the app, even after a crash
    NSURL *home;
    BOOL quitting;
}

- (void)applicationDidFinishLaunching:(NSNotification *)n {
    [self buildMenu];
    WKWebViewConfiguration *config = [WKWebViewConfiguration new];
    config.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
    web = [[WKWebView alloc] initWithFrame:NSZeroRect configuration:config];
    web.UIDelegate = self;
    web.navigationDelegate = self;
    window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 1280, 860)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        backing:NSBackingStoreBuffered defer:NO];
    window.title = [@"NRVL_NotesMaker " stringByAppendingString:NSBundle.mainBundle.infoDictionary[@"CFBundleShortVersionString"]];
    window.appearance = [NSAppearance appearanceNamed:NSAppearanceNameAqua];
    window.contentMinSize = NSMakeSize(375, 500);
    window.releasedWhenClosed = NO;
    window.delegate = self;
    window.contentView = web;
    [window center];
    [window setFrameAutosaveName:@"main"];
    [window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    [self startServer];
}

- (void)startServer {
    server = [NSTask new];
    server.executableURL = [NSBundle.mainBundle.resourceURL URLByAppendingPathComponent:@"server/server"];
    NSMutableDictionary *env = [NSProcessInfo.processInfo.environment mutableCopy];
    env[@"NOTESMAKER_WINDOW"] = @"1";
    server.environment = env;
    alive = [NSPipe pipe];
    NSPipe *out = [NSPipe pipe], *err = [NSPipe pipe];
    server.standardInput = alive;
    server.standardOutput = out;
    server.standardError = err;
    NSMutableString *line = [NSMutableString new], *log = [NSMutableString new];
    out.fileHandleForReading.readabilityHandler = ^(NSFileHandle *h) {
        NSData *data = h.availableData;
        if (!data.length) { h.readabilityHandler = nil; return; }
        NSString *text = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] ?: @"";
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self->home) return;
            [line appendString:text];
            NSUInteger end = [line rangeOfString:@"\n"].location;
            if (end == NSNotFound) return;
            self->home = [NSURL URLWithString:[line substringToIndex:end]];
            if (self->home) [self->web loadRequest:[NSURLRequest requestWithURL:self->home]];
        });
    };
    err.fileHandleForReading.readabilityHandler = ^(NSFileHandle *h) {
        NSData *data = h.availableData;
        if (!data.length) { h.readabilityHandler = nil; return; }
        NSString *text = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] ?: @"";
        dispatch_async(dispatch_get_main_queue(), ^{
            [log appendString:text];
            if (log.length > 4000) [log deleteCharactersInRange:NSMakeRange(0, log.length - 4000)];
        });
    };
    server.terminationHandler = ^(NSTask *t) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC / 5), dispatch_get_main_queue(), ^{
            if (self->quitting) return;
            self->quitting = YES;
            if (t.terminationStatus) {
                NSString *tail = log.length > 600 ? [log substringFromIndex:log.length - 600] : log;
                [self say:@"NRVL_NotesMaker stopped" text:tail.length ? tail : @"Open the app again."];
            }
            [NSApp terminate:nil];
        });
    };
    NSError *error = nil;
    if (![server launchAndReturnError:&error]) {
        quitting = YES;
        server = nil;
        [self say:@"NRVL_NotesMaker could not start" text:error.localizedDescription];
        [NSApp terminate:nil];
    }
}

- (void)say:(NSString *)title text:(NSString *)text {
    NSAlert *a = [NSAlert new];
    a.messageText = title;
    a.informativeText = text;
    [a runModal];
}

// ---------- quitting ----------

- (BOOL)windowShouldClose:(NSWindow *)w { [NSApp terminate:nil]; return NO; }

- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)app {
    if (quitting || !home) return NSTerminateNow;
    [web evaluateJavaScript:@"busy ? 1 : dirty ? 2 : 0" completionHandler:^(id busy, NSError *e) {
        BOOL stop = YES;
        if ([busy isKindOfClass:NSNumber.class] && [busy intValue]) {
            NSAlert *a = [NSAlert new];
            a.messageText = [busy intValue] == 1 ? @"Notes are still being made." : @"You have unsaved changes in the Edit tab.";
            a.informativeText = @"If you quit now, they are not saved.";
            [a addButtonWithTitle:@"Keep Working"];
            [a addButtonWithTitle:@"Quit"];
            stop = [a runModal] == NSAlertSecondButtonReturn;
        }
        if (stop) self->quitting = YES;
        [NSApp replyToApplicationShouldTerminate:stop];
    }];
    return NSTerminateLater;
}

- (void)applicationWillTerminate:(NSNotification *)n {
    quitting = YES;
    if (!server.running) return;
    [server terminate];
    for (int i = 0; i < 40 && server.running; i++) usleep(100000);  // it first stops a running AI command
}

// ---------- page ----------

- (void)webView:(WKWebView *)v decidePolicyForNavigationAction:(WKNavigationAction *)a decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    NSURL *url = a.request.URL;
    BOOL ours = [url.host isEqual:home.host] && [url.port isEqual:home.port];
    if (a.shouldPerformDownload) return decide(ours ? WKNavigationActionPolicyDownload : WKNavigationActionPolicyCancel);
    if (ours || [url.scheme isEqual:@"about"]) return decide(WKNavigationActionPolicyAllow);
    decide(WKNavigationActionPolicyCancel);
    if (a.navigationType == WKNavigationTypeLinkActivated && [@[@"https", @"http"] containsObject:url.scheme]) [NSWorkspace.sharedWorkspace openURL:url];
}

- (void)webView:(WKWebView *)v decidePolicyForNavigationResponse:(WKNavigationResponse *)r decisionHandler:(void (^)(WKNavigationResponsePolicy))decide {
    decide(r.canShowMIMEType ? WKNavigationResponsePolicyAllow : WKNavigationResponsePolicyDownload);
}

- (void)webView:(WKWebView *)v navigationAction:(WKNavigationAction *)a didBecomeDownload:(WKDownload *)d { d.delegate = self; }
- (void)webView:(WKWebView *)v navigationResponse:(WKNavigationResponse *)r didBecomeDownload:(WKDownload *)d { d.delegate = self; }

- (void)download:(WKDownload *)d decideDestinationUsingResponse:(NSURLResponse *)r suggestedFilename:(NSString *)name completionHandler:(void (^)(NSURL *))done {
    NSSavePanel *p = [NSSavePanel savePanel];
    p.nameFieldStringValue = name;
    [p beginSheetModalForWindow:window completionHandler:^(NSModalResponse answer) {
        if (answer != NSModalResponseOK) return done(nil);
        [NSFileManager.defaultManager removeItemAtURL:p.URL error:nil];  // the panel already asked about replacing
        done(p.URL);
    }];
}

- (void)download:(WKDownload *)d didFailWithError:(NSError *)e resumeData:(NSData *)data {
    if (e.code != NSURLErrorCancelled) [self say:@"The file was not saved" text:e.localizedDescription];
}

- (void)webView:(WKWebView *)v runOpenPanelWithParameters:(WKOpenPanelParameters *)o initiatedByFrame:(WKFrameInfo *)f completionHandler:(void (^)(NSArray<NSURL *> *))done {
    NSOpenPanel *p = [NSOpenPanel openPanel];
    p.allowsMultipleSelection = o.allowsMultipleSelection;
    [p beginSheetModalForWindow:window completionHandler:^(NSModalResponse answer) { done(answer == NSModalResponseOK ? p.URLs : nil); }];
}

- (void)webView:(WKWebView *)v runJavaScriptConfirmPanelWithMessage:(NSString *)m initiatedByFrame:(WKFrameInfo *)f completionHandler:(void (^)(BOOL))done {
    NSAlert *a = [NSAlert new];
    a.messageText = m;
    [a addButtonWithTitle:@"OK"];
    [a addButtonWithTitle:@"Cancel"];
    done([a runModal] == NSAlertFirstButtonReturn);
}

- (void)webViewWebContentProcessDidTerminate:(WKWebView *)v { if (home) [v loadRequest:[NSURLRequest requestWithURL:home]]; }

// ---------- menu: Copy and Paste need it ----------

- (void)buildMenu {
    NSMenu *bar = [NSMenu new];
    NSMenu *(^add)(NSString *) = ^(NSString *title) {
        NSMenuItem *item = [bar addItemWithTitle:title action:nil keyEquivalent:@""];
        return item.submenu = [[NSMenu alloc] initWithTitle:title];
    };
    NSMenu *m = add(@"NRVL_NotesMaker");
    [m addItemWithTitle:@"About NRVL_NotesMaker" action:@selector(orderFrontStandardAboutPanel:) keyEquivalent:@""];
    [m addItem:NSMenuItem.separatorItem];
    [m addItemWithTitle:@"Hide NRVL_NotesMaker" action:@selector(hide:) keyEquivalent:@"h"];
    [m addItemWithTitle:@"Quit NRVL_NotesMaker" action:@selector(terminate:) keyEquivalent:@"q"];
    m = add(@"Edit");
    [m addItemWithTitle:@"Undo" action:@selector(undo:) keyEquivalent:@"z"];
    [m addItemWithTitle:@"Redo" action:@selector(redo:) keyEquivalent:@"Z"];
    [m addItem:NSMenuItem.separatorItem];
    [m addItemWithTitle:@"Cut" action:@selector(cut:) keyEquivalent:@"x"];
    [m addItemWithTitle:@"Copy" action:@selector(copy:) keyEquivalent:@"c"];
    [m addItemWithTitle:@"Paste" action:@selector(paste:) keyEquivalent:@"v"];
    [m addItemWithTitle:@"Select All" action:@selector(selectAll:) keyEquivalent:@"a"];
    m = add(@"Window");
    [m addItemWithTitle:@"Minimize" action:@selector(performMiniaturize:) keyEquivalent:@"m"];
    [m addItemWithTitle:@"Close" action:@selector(performClose:) keyEquivalent:@"w"];
    NSApp.windowsMenu = m;
    NSApp.mainMenu = bar;
}

@end

int main(void) {
    @autoreleasepool {
        NSApplication *app = NSApplication.sharedApplication;
        App *delegate = [App new];
        app.delegate = delegate;
        app.activationPolicy = NSApplicationActivationPolicyRegular;
        [app run];
    }
    return 0;
}

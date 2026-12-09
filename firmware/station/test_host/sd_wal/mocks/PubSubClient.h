#pragma once
class PubSubClient { public: bool conn = true; bool connected() { return conn; } bool loop() { return true; } int state() { return 0; } };

#ifndef WKAL_PS5_LAUNCH_H
#define WKAL_PS5_LAUNCH_H

/* PS5 helpers for WebKit Auto Loader: user service, browser launch, app
 * jailbreak request and notifications. */

void wkal_user_service_init(void);
void wkal_user_service_term(void);
int wkal_open_browser(const char *url);
void wkal_send_notification(const char *fmt, ...);
void wkal_request_app_jailbreak(void);

#endif /* WKAL_PS5_LAUNCH_H */

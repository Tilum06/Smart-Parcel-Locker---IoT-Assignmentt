#pragma once
#include "central.h"

// Presentation-only rendering; production main.cpp never includes this helper.
inline central::View filming_view(const central::Central& controller) {
    auto view=controller.view();
    const bool deposit=view.title=="DEPOSIT PARCEL";
    view.title="DEMO "+view.title;
    view.node=true; // Simulated status; filming firmware never contacts a Node.
    if(controller.screen()==central::Screen::Access && deposit) {
        view.title="DEMO DEPOSIT";
        // Keep the assigned locker, replace technical state with instructions.
        const auto locker=view.lines[0];
        view.lines={locker,"Place parcel inside","Close the locker door","",
                    "When you have finished,","press # to confirm.",""};
        view.footer="# Confirm deposit";
    }
    if(controller.screen()==central::Screen::Closing) {
        view.title="DEMO CONFIRMING";
        view.lines={"Saving confirmation...","","Please wait","","","",""};
        view.footer="Please wait";
    }
    if(controller.screen()==central::Screen::Pickup) {
        view.title="DEMO PICKUP CODE";
        view.lines[0]="Enter demo parcel code";
        view.lines[1]="From Filming Demo App";
    }
    return view;
}
